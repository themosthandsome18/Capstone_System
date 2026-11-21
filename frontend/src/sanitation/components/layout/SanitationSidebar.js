import { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import logo from "../../assets/logoMauban.jpg";

const businessLinks = [
  { to: "/sanitation", label: "Sanitary Dashboard", end: true },
  { to: "/sanitation/requirements", label: "Types & Requirements" },
  {
    id: "establishment-records",
    label: "Establishment Records",
    children: [
      { to: "/sanitation/establishments", label: "Establishments" },
      { to: "/sanitation/tourism-resorts", label: "Tourism Resorts" },
    ],
  },
  { to: "/sanitation/inspections", label: "Inspection Management" },
  { to: "/sanitation/permits", label: "Permit Monitoring" },
  { to: "/sanitation/renewals", label: "Permit Renewal" },
  { to: "/sanitation/submissions", label: "Submission Tracking" },
  { to: "/sanitation/reports", label: "Report and Analytics" },
];

const householdLinks = [
  { to: "/sanitation/households", label: "Households Records" },
  { to: "/sanitation/community-report", label: "Community Concerns & Schedules" },
  { to: "/sanitation/gis-map", label: "GIS Map" },
  { to: "/sanitation/household-reports", label: "Report and Analytics" },
  { to: "/sanitation/activity-logs", label: "Activity Logs" },
];

const adminLinks = [
  { to: "/sanitation/staff", label: "Staff / Inspector Accounts" },
];

function isWithin(pathname, to) {
  return pathname === to || pathname.startsWith(`${to}/`);
}

function renderLink(item) {
  return (
    <NavLink
      key={item.to}
      to={item.to}
      end={item.end}
      className={({ isActive }) => `sanitation-link ${isActive ? "active" : ""}`}
    >
      {item.label}
    </NavLink>
  );
}

function SidebarGroup({ group }) {
  const { pathname } = useLocation();
  const childActive = group.children.some((child) => isWithin(pathname, child.to));
  const [open, setOpen] = useState(childActive);
  const listId = `sanitation-subnav-${group.id}`;

  // Opening a child route (by link, URL or history) always reveals the group.
  useEffect(() => {
    if (childActive) setOpen(true);
  }, [childActive]);

  return (
    <div className={`sanitation-link-group ${childActive ? "has-active" : ""}`}>
      <button
        type="button"
        className={`sanitation-link sanitation-group-toggle ${childActive ? "active-parent" : ""}`}
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((value) => !value)}
      >
        <span>{group.label}</span>
        <span className="sanitation-group-caret" aria-hidden="true">{open ? "▾" : "▸"}</span>
      </button>
      {open ? (
        <div id={listId} className="sanitation-sublinks" role="group" aria-label={group.label}>
          {group.children.map(renderLink)}
        </div>
      ) : null}
    </div>
  );
}

function SanitationSidebar() {
  const renderLinks = (links) =>
    links.map((item) =>
      item.children ? <SidebarGroup key={item.id} group={item} /> : renderLink(item)
    );

  return (
    <aside className="sanitation-sidebar">
      <div className="sanitation-brand">
        <img src={logo} alt="Mauban logo" className="sanitation-logo" />

        <div className="sanitation-brand-text">
          <h2>Mauban Municipality Health Office</h2>
          <p>Sanitary Section</p>
        </div>
      </div>

      <div className="sanitation-nav-group">
        <span className="nav-group-title">BUSINESS / PERMIT</span>
        {renderLinks(businessLinks)}
      </div>

      <div className="sanitation-nav-group household-group">
        <span className="nav-group-title">HOUSEHOLD</span>
        {renderLinks(householdLinks)}
      </div>

      <div className="sanitation-nav-group admin-group">
        <span className="nav-group-title">ADMINISTRATION</span>
        {renderLinks(adminLinks)}
      </div>
    </aside>
  );
}

export default SanitationSidebar;
