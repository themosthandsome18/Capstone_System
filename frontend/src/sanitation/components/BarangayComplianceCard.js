import { useMemo, useState } from "react";
import { Bar } from "react-chartjs-2";
import { COMPLIANCE_SEGMENTS, buildBarangayCompliance } from "../utils/barangayCompliance";

const TOP = 10;
// The window is as tall as the old Permit Size card's chart area, so the chart row keeps its height.
const WINDOW_HEIGHT = 188;
const ROW_HEIGHT = 22;

/** "Compliance by Barangay": a compact horizontal stacked bar for the right-hand slot of the report's chart row. */
export default function BarangayComplianceCard({ establishments }) {
  const rows = useMemo(() => buildBarangayCompliance(establishments), [establishments]);
  const [showAll, setShowAll] = useState(false);
  const shown = showAll ? rows : rows.slice(0, TOP);

  const data = useMemo(() => ({
    labels: shown.map((row) => row.barangay),
    datasets: COMPLIANCE_SEGMENTS.map((segment) => ({
      label: segment.label,
      data: shown.map((row) => row[segment.key]),
      backgroundColor: segment.color,
      borderWidth: 0,
      barThickness: 12,
    })),
  }), [shown]);

  const options = useMemo(() => ({
    indexAxis: "y",
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      // The legend is drawn below the window (HTML), so it stays in view when every barangay is shown.
      legend: { display: false },
      tooltip: {
        callbacks: {
          title: (items) => items[0]?.label || "",
          footer: (items) => {
            const row = shown[items[0]?.dataIndex];
            if (!row) return "";
            const lines = [`Total: ${row.total} establishment${row.total === 1 ? "" : "s"}`];
            if (row.notYetInspected) lines.push(`Not yet inspected: ${row.notYetInspected}`);
            return lines;
          },
        },
      },
    },
    scales: {
      x: { stacked: true, beginAtZero: true, ticks: { precision: 0, font: { size: 10 } }, grid: { color: "#e5ece8" } },
      y: { stacked: true, ticks: { autoSkip: false, font: { size: 10, weight: "bold" } }, grid: { display: false } },
    },
  }), [shown]);

  return (
    <section className="sanitary-report-card pie-chart-card barangay-compliance-card">
      <h3>Compliance by Barangay</h3>
      <p className="barangay-compliance-sub">Where establishments need attention, by barangay.</p>
      {rows.length ? (
        <>
          {/* A fixed window: showing every barangay scrolls inside it, so the card never grows. */}
          <div className="barangay-compliance-window">
            <div className="chart-canvas-wrap" style={{ height: `${showAll ? Math.max(WINDOW_HEIGHT, shown.length * ROW_HEIGHT + 56) : WINDOW_HEIGHT}px` }}>
              <Bar data={data} options={options} />
            </div>
          </div>
          <ul className="barangay-compliance-legend" aria-label="Legend">
            {COMPLIANCE_SEGMENTS.map((segment) => (
              <li key={segment.key}><i style={{ background: segment.color }} />{segment.label}</li>
            ))}
          </ul>
          {rows.length > TOP ? (
            <div className="barangay-compliance-more">
              {!showAll ? <span>Showing {TOP} of {rows.length} barangays</span> : null}
              <button type="button" onClick={() => setShowAll((value) => !value)}>
                {showAll ? `Show top ${TOP}` : `Show all ${rows.length} barangays`}
              </button>
            </div>
          ) : null}
        </>
      ) : (
        <p className="submission-empty">No establishments yet</p>
      )}
    </section>
  );
}
