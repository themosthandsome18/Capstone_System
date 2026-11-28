import { Outlet, useLocation } from "react-router-dom";
import { useSanitationData } from "../../context/SanitationDataContext";
import LoadingOverlay from "../../../shared/LoadingOverlay";
import PageLoader from "../../../shared/PageLoader";
import ErrorBoundary from "../../../shared/ErrorBoundary";
import useDocumentBranding from "../../../shared/useDocumentBranding";
import SanitationSidebar from "./SanitationSidebar";
import SanitationTopbar from "./SanitationTopbar";
import useSanitationAutoRefresh from "../../context/useSanitationAutoRefresh";

// Dashboard, Establishment Records and Inspection Management (Phase A).
const AUTO_REFRESH_PATHS = new Set([
  "/sanitation",
  "/sanitation/establishments",
  "/sanitation/inspections",
]);

const sanitationPageInfo = {
  "/sanitation": "Sanitary Dashboard",
  "/sanitation/requirements": "Types & Requirements",
  "/sanitation/establishments": "Establishment Records",
  "/sanitation/tourism-resorts": "Tourism Resorts",
  "/sanitation/inspections": "Inspection Management",
  "/sanitation/community-report": "Community Concerns & Schedules",
  "/sanitation/complaints": "Community Concerns & Schedules",
  "/sanitation/permits": "Permit Monitoring",
  "/sanitation/renewals": "Permit Renewal",
  "/sanitation/submissions": "Submission Tracking",
  "/sanitation/reports": "Report and Analytics",
  "/sanitation/households": "Household Records",
  "/sanitation/gis-map": "Sanitation GIS Map",
  "/sanitation/household-reports": "Household Report & Analytics",
  "/sanitation/activity-logs": "Activity Logs",
  "/sanitation/staff": "Staff / Inspector Accounts",
};

function SanitationAppShell() {
  const location = useLocation();
  const {
    loading,
    actionLoading,
    error,
    reload,
    dashboardData,
    establishments,
  } = useSanitationData();

  const currentPath = location.pathname.replace(/\/$/, "");
  const pageTitle =
    sanitationPageInfo[currentPath] || sanitationPageInfo["/sanitation"];

  useDocumentBranding({
    module: "sanitation",
    pageTitle,
  });

  // Quiet background refresh only on the pages that show these lists, and
  // never while the bootstrap is loading or its failure screen is shown.
  const bootstrapFailed = Boolean(error) && !dashboardData && (!establishments || establishments.length === 0);
  useSanitationAutoRefresh(AUTO_REFRESH_PATHS.has(currentPath) && !loading && !bootstrapFailed);

  // Show modern full-page animated loader while bootstrap data is loading
  if (loading) {
    return (
      <PageLoader
        message="Loading Sanitation Monitoring System..."
        subtext="Synchronizing establishments, permits, and inspections"
        variant="fullscreen"
        theme="sanitation"
      />
    );
  }

  // If initial bootstrap failed and there's no cached or loaded data, show clear retry UI
  if (error && !dashboardData && (!establishments || establishments.length === 0)) {
    return (
      <PageLoader
        message="Unable to Connect to Sanitation System"
        subtext="The backend server may still be waking up or experiencing high latency."
        variant="fullscreen"
        theme="sanitation"
        error={error}
        onRetry={reload}
      />
    );
  }

  return (
    <div className="sanitation-layout">
      <LoadingOverlay visible={actionLoading} message="Please wait..." theme="sanitation" />
      <SanitationSidebar />

      <div className="sanitation-main">
        <SanitationTopbar />
        <div className="sanitation-content">
          <ErrorBoundary featureName="Sanitation Section">
            <Outlet />
          </ErrorBoundary>
        </div>
      </div>
    </div>
  );
}

export default SanitationAppShell;