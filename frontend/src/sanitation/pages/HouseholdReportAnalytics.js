import React, { useEffect, useMemo, useState } from "react";
import {
  FiDownload,
  FiFileText,
  FiFilter,
  FiMapPin,
  FiPrinter,
  FiShield,
  FiUserCheck,
} from "react-icons/fi";
import {
  ArcElement,
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  Tooltip,
} from "chart.js";
import { Bar, Doughnut } from "react-chartjs-2";
import { useSanitationData } from "../context/SanitationDataContext";
import SanitaryVisualAnswer from "../components/SanitaryVisualAnswer";
import PageLoader from "../../shared/PageLoader";
import { buildBarangayHouseholdAnswers } from "./householdReportAnswers";
import {
  STATUS_SEGMENTS,
  rankBarangaysByNeedsAssistance,
} from "../utils/householdRiskShare";
import {
  BarangayPager,
  NoSurveyBarangays,
  OFF_PAGE_CLASS,
  useBarangayPage,
} from "../components/BarangayListControls";
import { prepareChartsForPrint, restoreChartsAfterPrint } from "../utils/householdReportPrint";
import "./HouseholdReportAnalytics.css";

// Barangays plotted in "Households per Barangay" (highest Needs Assistance share first); the
// breakdown table below lists every barangay.
const CHART_BARANGAY_LIMIT = 8;

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  ArcElement,
  Tooltip,
  Legend
);

function formatHouseholdStatus(status) {
  if (status === "for_completion" || status === "For Completion") return "For Compliance";
  if (status === "violation" || status === "Violation") return "Needs Assistance";
  if (status === "good_standing" || status === "Good Standing") return "Good Standing";
  return status || "Not recorded";
}

function statusClass(status = "") {
  if (status === "for_completion" || status === "For Completion" || status === "for-compliance")
    return "for-compliance";
  if (status === "violation" || status === "Violation" || status === "needs-assistance")
    return "needs-assistance";
  return status === "good_standing" || status === "Good Standing" ? "good-standing" : "";
}

function HouseholdReportAnalytics() {
  const data = useSanitationData();
  // Keep coverage outside the ready-only report so retries cannot reset it.
  const [selectedBarangay, setSelectedBarangay] = useState("all");
  const ready = data.householdReady === true && data.householdStatus === "success";

  if (!ready) {
    const pending = ["idle", "loading"].includes(data.householdStatus);
    return (
      <div className="household-report-page">
        <div className="household-report-header">
          <h1>Household Report &amp; Analytics</h1>
          <div className="household-report-actions">
            <button type="button" className="report-print-btn" disabled>
              <FiPrinter /> Print Report
            </button>
            <button type="button" className="report-export-btn" disabled>
              <FiDownload /> Export CSV
            </button>
          </div>
        </div>
        <p>Coverage: {selectedBarangay === "all" ? "All Mauban Barangays" : `Barangay ${selectedBarangay}`}</p>
        {pending ? (
          <PageLoader
            message="Loading household data..."
            subtext="The report will be available after household data has loaded."
            variant="content"
            theme="sanitation"
          />
        ) : (
          <div role="alert">
            <p>{data.householdError || "Household data is unavailable. Please retry."}</p>
            <button type="button" className="report-export-btn" onClick={() => data.reloadHouseholds()}>
              Retry household data
            </button>
          </div>
        )}
      </div>
    );
  }

  return (
    <HouseholdReportContent
      data={data}
      selectedBarangay={selectedBarangay}
      setSelectedBarangay={setSelectedBarangay}
    />
  );
}

// Mount calculations and report output only for a confirmed complete snapshot.
function HouseholdReportContent({ data, selectedBarangay, setSelectedBarangay }) {
  const {
    householdRecords,
    barangays = [],
    loading,
    error,
    reportData,
    refreshReportData,
  } = data;
  // Breakdown table order; the default is the highest Needs Assistance share first.
  const [tableSort, setTableSort] = useState("needs_assistance");

  useEffect(() => {
    if (!reportData && refreshReportData) {
      refreshReportData();
    }
  }, [reportData, refreshReportData]);

  // Redraw every chart at its printed card size before printing, and at its screen size afterwards
  // (see utils/householdReportPrint.js).
  useEffect(() => {
    const report = () => document.querySelector(".household-report-page");
    const getChart = (canvas) => ChartJS.getChart(canvas);
    const beforePrint = () => prepareChartsForPrint(report(), getChart);
    const afterPrint = () => restoreChartsAfterPrint(report(), getChart);
    window.addEventListener("beforeprint", beforePrint);
    window.addEventListener("afterprint", afterPrint);
    return () => {
      window.removeEventListener("beforeprint", beforePrint);
      window.removeEventListener("afterprint", afterPrint);
    };
  }, []);

  const barangayOptions = useMemo(() => {
    const names = Array.from(
      new Set(
        [
          ...barangays.map((b) => b.name),
          ...householdRecords.map((r) => r.barangay),
          ...(selectedBarangay === "all" ? [] : [selectedBarangay]),
        ].filter(Boolean)
      )
    ).sort((a, b) => a.localeCompare(b));
    return ["all", ...names];
  }, [householdRecords, barangays, selectedBarangay]);

  // Filter household records based on chosen barangay
  const activeRecords = useMemo(() => {
    if (selectedBarangay === "all") return householdRecords;
    return householdRecords.filter((r) => r.barangay === selectedBarangay);
  }, [householdRecords, selectedBarangay]);

  const selectedAnswers = useMemo(
    () => buildBarangayHouseholdAnswers(activeRecords, selectedBarangay),
    [activeRecords, selectedBarangay]
  );

  // Dynamic summary for the selected barangay or all
  const summary = useMemo(() => buildLocalSummary(activeRecords), [activeRecords]);

  // Dynamic waste distribution for active records
  const wasteDistribution = useMemo(() => {
    return {
      collected: activeRecords.filter((r) => r.waste_disposal === "collected").length,
      composted: activeRecords.filter((r) => r.waste_disposal === "composted").length,
      burned: activeRecords.filter((r) => r.waste_disposal === "burned").length,
      dumped: activeRecords.filter((r) => r.waste_disposal === "dumped").length,
    };
  }, [activeRecords]);

  // Dynamic water distribution for active records
  const waterDistribution = useMemo(() => {
    return {
      level1: activeRecords.filter((r) => r.water_level === "level_1").length,
      level2: activeRecords.filter((r) => r.water_level === "level_2").length,
      level3: activeRecords.filter((r) => r.water_level === "level_3").length,
    };
  }, [activeRecords]);

  const barangayData = useMemo(
    () => buildBarangayInfrastructure(activeRecords),
    [activeRecords]
  );

  // Needs Assistance as a share of each barangay's own households, highest first (ties: more
  // Needs Assistance households, then name), then the barangays with no survey yet.
  const rankedBarangays = useMemo(
    () => rankBarangaysByNeedsAssistance(
      barangayData.map((b) => ({ ...b, total: b.totalHouseholds })),
      selectedBarangay === "all" ? barangays.map((b) => b?.name || b) : []
    ),
    [barangayData, barangays, selectedBarangay]
  );

  const topBarangaysForChart = useMemo(
    () => rankedBarangays.surveyed.slice(0, CHART_BARANGAY_LIMIT),
    [rankedBarangays]
  );

  // 100% stacked: each bar is one barangay's households split by status (exact shares).
  const barangayBarChartData = useMemo(() => {
    return {
      labels: topBarangaysForChart.map((b) => b.barangay),
      datasets: STATUS_SEGMENTS.map((segment) => ({
        label: segment.label,
        data: topBarangaysForChart.map((b) => b.width[segment.key]),
        backgroundColor: segment.color,
        maxBarThickness: 26,
      })),
    };
  }, [topBarangaysForChart]);

  const barangayBarChartOptions = useMemo(() => {
    return {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "top",
          align: "end",
          labels: {
            boxWidth: 10,
            boxHeight: 10,
            usePointStyle: true,
            pointStyle: "circle",
            font: { size: 11, weight: "600" },
            color: "#475569",
            padding: 10,
          },
        },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 10,
          cornerRadius: 8,
          titleFont: { size: 12, weight: "bold" },
          bodyFont: { size: 11.5 },
          callbacks: {
            label: (ctx) => {
              const row = topBarangaysForChart[ctx.dataIndex];
              const segment = STATUS_SEGMENTS[ctx.datasetIndex];
              if (!row || !segment) return ` ${ctx.dataset.label}`;
              return ` ${segment.label}: ${row.percent[segment.key]}% (${row[segment.count] || 0} of ${row.total} households)`;
            },
          },
        },
      },
      scales: {
        x: {
          stacked: true,
          grid: { display: false },
          ticks: {
            font: { size: 11.5, weight: "600" },
            color: "#475569",
            maxRotation: 25,
            minRotation: 0,
          },
        },
        y: {
          stacked: true,
          beginAtZero: true,
          max: 100,
          grid: { color: "#f1f5f9" },
          ticks: {
            font: { size: 11 },
            color: "#64748b",
            stepSize: 25,
            callback: (value) => `${value}%`,
          },
        },
      },
    };
  }, [topBarangaysForChart]);

  const tableBarangays = useMemo(() => {
    const surveyed = [...rankedBarangays.surveyed];
    if (tableSort === "name") surveyed.sort((a, b) => a.barangay.localeCompare(b.barangay));
    if (tableSort === "total") {
      surveyed.sort((a, b) => b.total - a.total || a.barangay.localeCompare(b.barangay));
    }
    return { surveyed, noSurvey: rankedBarangays.noSurvey };
  }, [rankedBarangays, tableSort]);

  // 10 surveyed barangays per screen page; a new sort or barangay filter starts again at page 1.
  const tablePager = useBarangayPage(tableBarangays.surveyed.length, `${tableSort}|${selectedBarangay}`);

  const wasteChartData = useMemo(() => {
    return {
      labels: ["Collected by LGU", "Composted", "Burned", "Dumped"],
      datasets: [
        {
          data: [
            wasteDistribution.collected || 0,
            wasteDistribution.composted || 0,
            wasteDistribution.burned || 0,
            wasteDistribution.dumped || 0,
          ],
          backgroundColor: ["#10b981", "#0d9488", "#f59e0b", "#ef4444"],
          borderWidth: 2,
          borderColor: "#ffffff",
          hoverOffset: 6,
        },
      ],
    };
  }, [wasteDistribution]);

  const wasteDonutOptions = useMemo(() => {
    const total =
      (wasteDistribution.collected || 0) +
      (wasteDistribution.composted || 0) +
      (wasteDistribution.burned || 0) +
      (wasteDistribution.dumped || 0);

    return {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "66%",
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            boxWidth: 10,
            boxHeight: 10,
            usePointStyle: true,
            pointStyle: "circle",
            font: { size: 11.5, weight: "600" },
            color: "#334155",
            padding: 10,
            generateLabels: (chart) => {
              const data = chart.data;
              return data.labels.map((label, i) => {
                const val = data.datasets[0].data[i] || 0;
                const pct = total ? Math.round((val / total) * 100) : 0;
                return {
                  text: `${label}: ${val} (${pct}%)`,
                  fillStyle: data.datasets[0].backgroundColor[i],
                  strokeStyle: data.datasets[0].backgroundColor[i],
                  lineWidth: 0,
                  index: i,
                };
              });
            },
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const val = ctx.parsed || 0;
              const pct = total ? Math.round((val / total) * 100) : 0;
              return ` ${ctx.label}: ${val} households (${pct}%)`;
            },
          },
        },
      },
    };
  }, [wasteDistribution]);

  const waterChartData = useMemo(() => {
    return {
      labels: [
        "Level I (Spring/Well/Rain)",
        "Level II (Communal Faucet)",
        "Level III (Piped MWSS)",
      ],
      datasets: [
        {
          data: [
            waterDistribution.level1 || 0,
            waterDistribution.level2 || 0,
            waterDistribution.level3 || 0,
          ],
          backgroundColor: ["#f59e0b", "#0d9488", "#10b981"],
          borderWidth: 2,
          borderColor: "#ffffff",
          hoverOffset: 6,
        },
      ],
    };
  }, [waterDistribution]);

  const waterDonutOptions = useMemo(() => {
    const total =
      (waterDistribution.level1 || 0) +
      (waterDistribution.level2 || 0) +
      (waterDistribution.level3 || 0);

    return {
      responsive: true,
      maintainAspectRatio: false,
      cutout: "66%",
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            boxWidth: 10,
            boxHeight: 10,
            usePointStyle: true,
            pointStyle: "circle",
            font: { size: 11.5, weight: "600" },
            color: "#334155",
            padding: 10,
            generateLabels: (chart) => {
              const data = chart.data;
              return data.labels.map((label, i) => {
                const val = data.datasets[0].data[i] || 0;
                const pct = total ? Math.round((val / total) * 100) : 0;
                return {
                  text: `${label}: ${val} (${pct}%)`,
                  fillStyle: data.datasets[0].backgroundColor[i],
                  strokeStyle: data.datasets[0].backgroundColor[i],
                  lineWidth: 0,
                  index: i,
                };
              });
            },
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const val = ctx.parsed || 0;
              const pct = total ? Math.round((val / total) * 100) : 0;
              return ` ${ctx.label}: ${val} households (${pct}%)`;
            },
          },
        },
      },
    };
  }, [waterDistribution]);

  function handlePrint() {
    if (data.householdReady !== true || data.householdStatus !== "success") return;
    window.print();
  }

  function handleExport() {
    if (data.householdReady !== true || data.householdStatus !== "success") return;
    const isSpecific = selectedBarangay !== "all";
    const filename = isSpecific
      ? `household-sanitation-report-${selectedBarangay.toLowerCase().replaceAll(" ", "-")}.csv`
      : "household-sanitation-report-all-barangays.csv";

    let headers = [];
    let rows = [];

    if (isSpecific) {
      headers = [
        "Household Code",
        "Household Head",
        "Barangay",
        "Members",
        "Toilet Type",
        "Water Level",
        "Water Source",
        "Waste Disposal",
        "Status",
      ];
      rows = activeRecords.map((r) => [
        r.household_code || "",
        r.household_head || "",
        r.barangay || "",
        r.total_members || 0,
        r.toilet_type_label || r.toilet_type || "",
        r.water_level_label || r.water_level || "",
        r.water_source || "",
        r.waste_disposal_label || r.waste_disposal || "",
        formatHouseholdStatus(r.status),
      ]);
    } else {
      headers = [
        "Barangay",
        "Total Households",
        "Safe Toilet",
        "Piped Water",
        "Proper Waste",
        "Needs Assistance",
        "For Compliance",
        "Good Standing",
      ];
      rows = barangayData.map((item) => [
        item.barangay,
        item.totalHouseholds,
        item.safeToilet,
        item.pipedWater,
        item.properWaste,
        item.atRisk,
        item.forCompletion,
        item.goodStanding,
      ]);
    }

    const csvContent = [headers, ...rows]
      .map((line) =>
        line
          .map((value) => `"${String(value ?? "").replaceAll('"', '""')}"`)
          .join(",")
      )
      .join("\n");

    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(url);
  }

  if (loading) {
    return (
      <div className="household-report-page">
        <PageLoader
          message="Loading Household Report Analytics..."
          subtext="Compiling barangay sanitation profiles and infrastructure"
          variant="content"
          theme="sanitation"
        />
      </div>
    );
  }

  const isSpecificBarangay = selectedBarangay !== "all";

  return (
    <div className="household-report-page">
      {/* ── Official Printable Header (Visible during Print) ── */}
      <div className="household-print-header">
        <div className="print-header-top">
          <h3>REPUBLIC OF THE PHILIPPINES</h3>
          <h4>PROVINCE OF QUEZON • MUNICIPALITY OF MAUBAN</h4>
          <h2>MUNICIPAL HEALTH OFFICE — SANITARY SECTION</h2>
          <p>BARANGAY SANITATION ASSESSMENT &amp; COMPLIANCE REPORT</p>
        </div>
        <div className="print-header-meta">
          <div>
            <strong>COVERAGE AREA:</strong>{" "}
            <span>{isSpecificBarangay ? `Barangay ${selectedBarangay}` : "All Mauban Barangays (Municipal-wide)"}</span>
          </div>
          <div>
            <strong>DATE GENERATED:</strong>{" "}
            <span>{new Date().toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })}</span>
          </div>
        </div>
      </div>

      {/* ── Web Page Header ── */}
      <div className="household-report-header">
        <div>
          <h1>Household Report &amp; Analytics</h1>
          <p>
            {isSpecificBarangay
              ? `Barangay Sanitation Assessment Profile for Brgy. ${selectedBarangay}`
              : "Municipal-wide household sanitation profile, infrastructure, and compliance dashboard"}
          </p>
        </div>

        <div className="household-report-actions">
          <button type="button" className="report-print-btn" onClick={handlePrint}>
            <FiPrinter />
            {isSpecificBarangay ? `Print Brgy. ${selectedBarangay} Report` : "Print Report"}
          </button>

          <button type="button" className="report-export-btn" onClick={handleExport}>
            <FiDownload />
            Export CSV
          </button>
        </div>
      </div>

      {error ? <p className="sanitation-error-text">{error}</p> : null}

      {/* ── Barangay Filter Selector Toolbar ── */}
      <div className="household-barangay-filter-bar">
        <div className="hh-filter-left">
          <label htmlFor="hh-barangay-select">
            <FiFilter /> Filter by Barangay:
          </label>
          <select
            id="hh-barangay-select"
            value={selectedBarangay}
            onChange={(e) => setSelectedBarangay(e.target.value)}
          >
            {barangayOptions.map((b) => (
              <option key={b} value={b}>
                {b === "all" ? "All Mauban Barangays (Municipal Summary)" : `Brgy. ${b}`}
              </option>
            ))}
          </select>
        </div>

        {isSpecificBarangay ? (
          <div className="hh-filter-badge">
            <FiMapPin /> Showing data strictly for <strong>Brgy. {selectedBarangay}</strong> ({activeRecords.length} households)
          </div>
        ) : (
          <div className="hh-filter-badge municipal">
            <FiShield /> Showing consolidated data across <strong>{barangayData.length} Barangays</strong> ({householdRecords.length} total households)
          </div>
        )}
      </div>

      {!activeRecords.length && (
        <p role="status">No household records available for this coverage area. Percentages and compliance cannot be assessed.</p>
      )}

      {/* ── Stat Summary Cards ── */}
      <div className="household-report-stat-grid">
        <StatCard
          title={isSpecificBarangay ? `Total Households (Brgy. ${selectedBarangay})` : "Total Households"}
          value={summary.totalHouseholds || 0}
          color="blue"
        />
        <StatCard
          title="Good Standing"
          value={activeRecords.filter((item) => item.status === "good_standing").length}
          color="green"
        />
        <StatCard
          title="For Compliance"
          value={activeRecords.filter((item) => item.status === "for_completion").length}
          color="orange"
        />
        <StatCard
          title="Needs Assistance"
          value={summary.atRiskHouseholds || 0}
          color="red"
        />
      </div>

      {/* ── Charts Grid (Evenly Balanced with Chart.js) ── */}
      <div className="household-report-chart-grid">
        {!isSpecificBarangay ? (
          <section className="household-report-card">
            <div className="household-report-card-header">
              <h3>Households per Barangay</h3>
              <small className="hh-chart-subtitle">
                Share of each barangay's households by status, highest Needs Assistance first
                {rankedBarangays.surveyed.length > topBarangaysForChart.length
                  ? ` (top ${topBarangaysForChart.length} of ${rankedBarangays.surveyed.length}; all in the table below)`
                  : ""}
              </small>
            </div>
            <div className="hh-chart-container">
              {topBarangaysForChart.length ? (
                <Bar data={barangayBarChartData} options={barangayBarChartOptions} />
              ) : (
                <p className="household-empty-text">No barangay data found.</p>
              )}
            </div>
          </section>
        ) : (
          <section className="household-report-card">
            <div className="household-report-card-header">
              <h3>Water Access Levels (Brgy. {selectedBarangay})</h3>
              <small className="hh-chart-subtitle">
                {summary.totalHouseholds || 0} total households in Brgy. {selectedBarangay}
              </small>
            </div>
            <div className="hh-chart-container hh-donut-container">
              {activeRecords.length ? <Doughnut data={waterChartData} options={waterDonutOptions} /> : <p>No water access data.</p>}
            </div>
          </section>
        )}

        <section className="household-report-card">
          <div className="household-report-card-header">
            <h3>Waste Disposal Methods {isSpecificBarangay ? `(Brgy. ${selectedBarangay})` : ""}</h3>
            <small className="hh-chart-subtitle">
              Sanitary solid waste management and collection distribution
            </small>
          </div>

          <div className="hh-chart-container hh-donut-container">
            {activeRecords.length ? <Doughnut data={wasteChartData} options={wasteDonutOptions} /> : <p>No waste disposal data.</p>}
          </div>
        </section>
      </div>

      {/* ── Table Section: Municipal Infrastructure or Specific Barangay Household List ── */}
      {!isSpecificBarangay ? (
        <section className="infra-card">
          <div className="infra-card-header hh-print-keep-with-next">
            <div className="infra-title">
              <FiMapPin />
              <div>
                <h3>Sanitation Infrastructure by Barangay</h3>
                <p>Access to safe toilets, piped water, and proper waste disposal across Mauban</p>
              </div>
            </div>

            <div className="infra-legend">
              <span>Safe Toilet</span>
              <span>Piped Water</span>
              <span>Proper Waste</span>
            </div>

            <label className="hh-table-sort">
              <span>Sort by</span>
              <select aria-label="Sort barangays" value={tableSort}
                onChange={(event) => setTableSort(event.target.value)}>
                <option value="needs_assistance">Needs Assistance % (highest first)</option>
                <option value="name">Barangay name</option>
                <option value="total">Total households</option>
              </select>
            </label>
          </div>

          <div className="infra-table-container">
            <table className="infra-table">
              <thead>
                <tr>
                  <th style={{ width: "18%" }}>Barangay</th>
                  <th style={{ width: "11%" }}>Total Households</th>
                  <th style={{ width: "17%" }}>Safe Toilet</th>
                  <th style={{ width: "17%" }}>Piped Water</th>
                  <th style={{ width: "17%" }}>Proper Waste</th>
                  <th style={{ width: "20%" }}>Status Breakdown</th>
                </tr>
              </thead>

              <tbody>
                {tableBarangays.surveyed.length ? (
                  tableBarangays.surveyed.map((item, index) => {
                    const toiletPercent = getPercent(item.safeToilet, item.totalHouseholds);
                    const waterPercent = getPercent(item.pipedWater, item.totalHouseholds);
                    const wastePercent = getPercent(item.properWaste, item.totalHouseholds);

                    return (
                      <tr key={item.barangay}
                        className={tablePager.isOnPage(index) ? undefined : OFF_PAGE_CLASS}>
                        <td>
                          <button
                            type="button"
                            className="link-style-btn"
                            onClick={() => setSelectedBarangay(item.barangay)}
                            title={`Click to filter strictly for Brgy. ${item.barangay}`}
                          >
                            <strong>{item.barangay}</strong> &rarr;
                          </button>
                        </td>
                        <td>
                          <span style={{ fontSize: "15px", fontWeight: "800", color: "#0f172a" }}>
                            {item.totalHouseholds}
                          </span>
                        </td>

                        <td>
                          <Progress
                            color="green"
                            percent={toiletPercent}
                            value={`${item.safeToilet} (${toiletPercent}%)`}
                          />
                        </td>

                        <td>
                          <Progress
                            color="orange"
                            percent={waterPercent}
                            value={`${item.pipedWater} (${waterPercent}%)`}
                          />
                        </td>

                        <td>
                          <Progress
                            color="red"
                            percent={wastePercent}
                            value={`${item.properWaste} (${wastePercent}%)`}
                          />
                        </td>

                        <td className="hh-breakdown-td">
                          <div className="hh-breakdown-cell">
                            {item.totalHouseholds > 0 && (
                              <div className="hh-breakdown-bar">
                                <span
                                  className="hh-seg-good"
                                  style={{ width: `${getPercent(item.goodStanding, item.totalHouseholds)}%` }}
                                  title={`Good Standing: ${item.goodStanding} (${getPercent(item.goodStanding, item.totalHouseholds)}%)`}
                                />
                                <span
                                  className="hh-seg-comp"
                                  style={{ width: `${getPercent(item.forCompletion, item.totalHouseholds)}%` }}
                                  title={`For Compliance: ${item.forCompletion} (${getPercent(item.forCompletion, item.totalHouseholds)}%)`}
                                />
                                <span
                                  className="hh-seg-risk"
                                  style={{ width: `${getPercent(item.atRisk, item.totalHouseholds)}%` }}
                                  title={`Needs Assistance: ${item.atRisk} (${getPercent(item.atRisk, item.totalHouseholds)}%)`}
                                />
                              </div>
                            )}

                            <div className="hh-breakdown-chips">
                              <span className="hh-chip hh-chip-good" title="Good Standing">
                                <span className="hh-chip-dot" />
                                <strong>{item.goodStanding}</strong> Good
                              </span>
                              <span className="hh-chip hh-chip-comp" title="For Compliance">
                                <span className="hh-chip-dot" />
                                <strong>{item.forCompletion}</strong> Compliance
                              </span>
                              <span className="hh-chip hh-chip-risk" title="Needs Assistance">
                                <span className="hh-chip-dot" />
                                <strong>{item.atRisk}</strong> Assistance ({item.percent.needsAssistance}%)
                              </span>
                            </div>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                ) : (
                  <tr>
                    <td colSpan="6" className="household-empty">
                      No household infrastructure records found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <div className="hh-table-footer">
            <BarangayPager pager={tablePager} label="Infrastructure barangay" />
            <NoSurveyBarangays names={tableBarangays.noSurvey} onSelect={setSelectedBarangay} />
          </div>
        </section>
      ) : (
        /* Specific Barangay Detailed Household Roster */
        <section className="infra-card">
          <div className="infra-card-header hh-print-keep-with-next">
            <div className="infra-title">
              <FiUserCheck />
              <div>
                <h3>Household Sanitation Registry — Brgy. {selectedBarangay}</h3>
                <p>Individual sanitary survey records for residents in Brgy. {selectedBarangay}</p>
              </div>
            </div>

            <button
              type="button"
              className="hh-view-all-btn"
              onClick={() => setSelectedBarangay("all")}
            >
              &larr; View All Barangays
            </button>
          </div>

          <div className="infra-table-container">
            <table className="infra-table specific-roster">
              <thead>
                <tr>
                  <th style={{ width: "13%" }}>Code</th>
                  <th style={{ width: "22%" }}>Household Head</th>
                  <th style={{ width: "8%" }}>Members</th>
                  <th style={{ width: "17%" }}>Toilet Facility</th>
                  <th style={{ width: "15%" }}>Water Source</th>
                  <th style={{ width: "13%" }}>Waste Disposal</th>
                  <th style={{ width: "12%" }}>Sanitation Status</th>
                </tr>
              </thead>
              <tbody>
                {activeRecords.length ? (
                  activeRecords.map((r) => (
                    <tr key={r.id}>
                      <td><code>{r.household_code || "--"}</code></td>
                      <td>
                        <strong>{r.household_head}</strong>
                        <small style={{ display: "block", color: "#64748b" }}>{r.address || `Brgy. ${r.barangay}`}</small>
                      </td>
                      <td>{r.total_members}</td>
                      <td>{r.toilet_type_label || r.toilet_type}</td>
                      <td>
                        {r.water_level_label || r.water_level}
                        {r.water_source ? ` (${r.water_source})` : ""}
                      </td>
                      <td>{r.waste_disposal_label || r.waste_disposal}</td>
                      <td>
                        <span className={`household-status ${statusClass(r.status)}`}>
                          {formatHouseholdStatus(r.status)}
                        </span>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan="7" className="household-empty">
                      No household records found in Brgy. {selectedBarangay}.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Insights Section */}
      <div className="household-insights-section" style={{ marginTop: "24px" }}>
        <h3 className="hh-print-keep-with-next" style={{ margin: "0 0 16px", fontSize: "18px", fontWeight: "800", color: "#0f172a" }}>
          Household Insights &amp; Actionables
        </h3>
        <div className="household-insights-grid">
          {(activeRecords.length ? [
            ...selectedAnswers,
            // Preserve the existing municipal establishment overview only in the all-area view.
            ...(!isSpecificBarangay ? (reportData?.questionAnswers || [])
              .filter((item) => item.id === "barangay_risk") : []),
          ] : [])
            ?.filter((item) =>
              [
                "household_poor_barangays",
                "household_risk_barangay",
                "household_safe_toilet_barangays",
                "household_no_water_barangays",
                "household_compliance_rate",
                "household_waste_distribution",
                "priority_households",
                "risk_factor",
                "barangay_risk",
              ].includes(item.id)
            )
            .map((item) => {
              const titles = {
                household_poor_barangays: "Poor Sanitation by Barangay",
                household_risk_barangay: "Highest Sanitation Concern Count",
                household_safe_toilet_barangays: "Safe Toilet Facilities by Barangay",
                household_no_water_barangays: "Lack of Piped Water by Barangay",
                household_compliance_rate: "Household Compliance Rate",
                household_waste_distribution: "Waste Disposal Methods",
                priority_households: "Priority Households (High Risk)",
                risk_factor: "Top Contributing Risk Factor",
                barangay_risk: "Barangay Risk Overview",
              };
              return (
                <div
                  key={item.id}
                  className="sanitary-question-item"
                  style={{
                    boxShadow: "0 10px 25px rgba(34, 72, 55, 0.12)",
                    background: "#ffffff",
                    border: "1px solid #d7e5e1",
                    borderRadius: "14px",
                    padding: "24px 26px",
                    display: "flex",
                    flexDirection: "column",
                    gap: "14px",
                    minHeight: "290px",
                    overflow: "visible",
                    justifyContent: "space-between",
                  }}
                >
                  <div>
                    <h4
                      style={{
                        margin: 0,
                        fontSize: "15.5px",
                        fontWeight: "800",
                        color: "#0f172a",
                        lineHeight: "1.4",
                      }}
                    >
                      {titles[item.id] || item.id}
                    </h4>
                    <SanitaryVisualAnswer item={item} summary={{}} />
                  </div>
                  <p
                    style={{
                      margin: "auto 0 0",
                      border: "1px solid #e2e8f0",
                      padding: "12px 16px",
                      background: "#f8fafc",
                      borderRadius: "8px",
                      fontSize: "13.5px",
                      color: "#334155",
                      lineHeight: "1.55",
                      fontWeight: "500",
                    }}
                  >
                    {item.answer}
                  </p>
                </div>
              );
            })}
        </div>
      </div>

      {/* ── Official Sign-off block for Printouts (printed last, after the insights) ── */}
      <div className="household-print-signatures">
        <div className="signature-box">
          <div className="sign-line" />
          <strong>Sanitary Inspector / Encoder</strong>
          <span>Municipal Health Office - Mauban</span>
        </div>
        <div className="signature-box">
          <div className="sign-line" />
          <strong>Dr. Municipal Health Officer</strong>
          <span>Head of Municipal Health Services</span>
        </div>
      </div>
    </div>
  );
}

function StatCard({ title, value, color }) {
  return (
    <div className="household-report-stat-card">
      <div>
        <p>{title}</p>
        <h2>{value}</h2>
      </div>

      <FiFileText className={color} />
    </div>
  );
}

function Progress({ color, value, percent }) {
  return (
    <div className="infra-progress-wrap">
      <div className="infra-progress">
        <span className={color} style={{ width: `${percent}%` }} />
      </div>
      <strong className="infra-progress-value">{value}</strong>
    </div>
  );
}

function buildLocalSummary(records) {
  const total = records.length;
  const withSanitaryFacility = records.filter(
    (item) => ["water_sealed", "pour_flush", "pit_latrine"].includes(item.toilet_type)
  ).length;

  const withWaterAccess = records.filter((item) =>
    ["level_2", "level_3"].includes(item.water_level)
  ).length;

  return {
    totalHouseholds: total,
    withSanitaryFacility,
    sanitaryFacilityCoverage: total
      ? Math.round((withSanitaryFacility / total) * 100)
      : 0,
    withWaterAccess,
    waterAccessCoverage: total ? Math.round((withWaterAccess / total) * 100) : 0,
    atRiskHouseholds: records.filter((item) => item.status === "violation").length,
  };
}

function buildBarangayInfrastructure(records) {
  const grouped = {};

  records.forEach((record) => {
    const barangay = record.barangay || "Unspecified";

    if (!grouped[barangay]) {
      grouped[barangay] = {
        barangay,
        totalHouseholds: 0,
        safeToilet: 0,
        pipedWater: 0,
        properWaste: 0,
        atRisk: 0,
        forCompletion: 0,
        goodStanding: 0,
      };
    }

    grouped[barangay].totalHouseholds += 1;

    if (["water_sealed", "pour_flush", "pit_latrine"].includes(record.toilet_type)) {
      grouped[barangay].safeToilet += 1;
    }

    if (["level_2", "level_3"].includes(record.water_level)) {
      grouped[barangay].pipedWater += 1;
    }

    if (["collected", "composted"].includes(record.waste_disposal)) {
      grouped[barangay].properWaste += 1;
    }

    if (record.status === "violation") {
      grouped[barangay].atRisk += 1;
    }

    if (record.status === "for_completion") {
      grouped[barangay].forCompletion += 1;
    }

    if (record.status === "good_standing") {
      grouped[barangay].goodStanding += 1;
    }
  });

  return Object.values(grouped).sort((a, b) => a.barangay.localeCompare(b.barangay));
}



function getPercent(value, total) {
  if (!total) {
    return 0;
  }

  return Math.round((value / total) * 100);
}

export default HouseholdReportAnalytics;
