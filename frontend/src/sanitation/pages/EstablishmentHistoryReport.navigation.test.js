import React from "react";
import "@testing-library/jest-dom";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import EstablishmentHistoryReport from "./EstablishmentHistoryReport";
import * as api from "../services/sanitationApi";
import fixture from "./establishmentReport.fixture.json";
jest.mock("../services/sanitationApi");
const select=(id)=>fireEvent.change(screen.getByLabelText("Select establishment"),{target:{value:id}});
const ready=()=>waitFor(()=>expect(screen.getByRole("button",{name:"Reload report data"})).toBeEnabled());
const older=()=>screen.getByRole("button",{name:"Older inspection"});
const newer=()=>screen.getByRole("button",{name:"Newer inspection"});
const selected=()=>document.querySelector(".ehr-screen-inspection .ehr-inspection");
beforeEach(()=>{
 jest.resetAllMocks();window.print=jest.fn();
 api.fetchSanitationEstablishments.mockResolvedValue(fixture.establishments);
 api.fetchSanitationInspections.mockResolvedValue(fixture.inspections);
 api.fetchSanitationRenewals.mockResolvedValue(fixture.renewals);
});
test("one current card, left Older/right Newer, no wrap and all boundary states",async()=>{
 render(<EstablishmentHistoryReport/>);await ready();select("1");
 expect(document.querySelectorAll(".ehr-screen-inspection .ehr-inspection")).toHaveLength(1);
 expect(selected()).toHaveAttribute("aria-label","Inspection 12");
 expect(screen.getByText("Inspection 4 of 4")).toBeInTheDocument();expect(newer()).toBeDisabled();
 fireEvent.click(older());expect(selected()).toHaveAttribute("aria-label","Inspection 11");
 fireEvent.click(older());expect(selected()).toHaveAttribute("aria-label","Inspection 10");
 fireEvent.click(older());expect(selected()).toHaveAttribute("aria-label","Inspection 13");expect(older()).toBeDisabled();
 fireEvent.click(older());expect(selected()).toHaveAttribute("aria-label","Inspection 13");
 fireEvent.click(newer());expect(selected()).toHaveAttribute("aria-label","Inspection 10");
 select("2");expect(selected()).toHaveAttribute("aria-label","Inspection 22");expect(older()).toBeDisabled();expect(newer()).toBeDisabled();
 select("3");expect(selected()).toBeNull();expect(screen.queryByRole("button",{name:"Older inspection"})).toBeNull();
});
test("missing ordering metadata is a visible error and cannot produce a partial print",async()=>{
 api.fetchSanitationInspections.mockResolvedValue([{id:1,establishment:1,is_draft:false,inspection_date:"2026-03-01"}]);
 render(<EstablishmentHistoryReport/>);
 await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent(/ordering metadata/));
 expect(screen.getByRole("button",{name:"Print selected establishment"})).toBeDisabled();
 expect(selected()).toBeNull();
});
test("same date uses microseconds, equivalent offsets and numeric IDs",async()=>{
 api.fetchSanitationInspections.mockResolvedValue([
  {id:9,establishment:1,is_draft:false,inspection_date:"2026-03-01",finalized_at:"2026-03-01T02:00:00.123457Z"},
  {id:10,establishment:1,is_draft:false,inspection_date:"2026-03-01",finalized_at:"2026-03-01T10:00:00.123456+08:00"},
  {id:8,establishment:1,is_draft:false,inspection_date:"2026-03-01",finalized_at:"2026-03-01T02:00:00.123457Z"},
 ]);
 render(<EstablishmentHistoryReport/>);await ready();select("1");
 expect(selected()).toHaveAttribute("aria-label","Inspection 9");
 fireEvent.click(older());expect(selected()).toHaveAttribute("aria-label","Inspection 8");
 fireEvent.click(older());expect(selected()).toHaveAttribute("aria-label","Inspection 10");
});
test("selection stays by ID across rerender, inserted newest and reorder; removal is announced",async()=>{
 const view=render(<EstablishmentHistoryReport/>);await ready();select("1");fireEvent.click(older());
 view.rerender(<EstablishmentHistoryReport/>);expect(selected()).toHaveAttribute("aria-label","Inspection 11");
 const extra={id:99,establishment:1,is_draft:false,inspection_date:"2026-06-01",finalized_at:"2026-06-01T02:00:00.000001Z"};
 api.fetchSanitationInspections.mockResolvedValueOnce([extra,...fixture.inspections].reverse());
 fireEvent.click(screen.getByRole("button",{name:"Reload report data"}));await ready();
 expect(selected()).toHaveAttribute("aria-label","Inspection 11");
 api.fetchSanitationInspections.mockResolvedValueOnce([extra,...fixture.inspections.filter(r=>r.id!==11)]);
 fireEvent.click(screen.getByRole("button",{name:"Reload report data"}));await ready();
 expect(selected()).toHaveAttribute("aria-label","Inspection 99");
 await waitFor(()=>expect(screen.getByRole("status",{name:"Inspection selection update"})).toHaveTextContent(/no longer available/));
});
test("print and page-print copies retain all history in the original order independently of selection",async()=>{
 render(<EstablishmentHistoryReport/>);await ready();select("1");fireEvent.click(older());
 const pagePrint=document.querySelector(".ehr-all-inspections-print");
 expect([...pagePrint.querySelectorAll("article")].map(r=>r.getAttribute("aria-label"))).toEqual(["Inspection 10","Inspection 11","Inspection 12","Inspection 13"]);
 fireEvent.click(screen.getByRole("button",{name:"Print selected establishment"}));
 const print=document.querySelector("body > .establishment-history-print");
 expect([...print.querySelectorAll("article")].map(r=>r.getAttribute("aria-label"))).toEqual(["Inspection 10","Inspection 11","Inspection 12","Inspection 13"]);
 expect(within(print).queryByRole("button")).toBeNull();
 expect(print).toHaveTextContent("Recorded checklist note A");expect(print).toHaveTextContent("Recorded earlier finding A");
 expect(selected()).toHaveAttribute("aria-label","Inspection 11");
 act(()=>window.dispatchEvent(new Event("afterprint")));
});

test("bounded viewer has mutually exclusive accessible tabs following the selected inspection",async()=>{
 render(<EstablishmentHistoryReport/>);await ready();select("1");
 const panel=()=>screen.getByRole("tabpanel");
 expect(screen.getAllByRole("tab").map(t=>t.textContent)).toEqual(["Overview","Checklist","Renewals"]);
 expect(screen.getByRole("tab",{name:"Overview"})).toHaveAttribute("aria-selected","true");
 expect(panel()).toHaveClass("ehr-viewer-panel");
 expect(within(panel()).getByText("Recorded deficiency A")).toBeInTheDocument();
 expect(within(panel()).queryByText("Recorded requirement A")).toBeNull();
 fireEvent.click(screen.getByRole("tab",{name:"Checklist"}));
 expect(within(panel()).getByText("Recorded requirement A")).toBeInTheDocument();
 expect(within(panel()).queryByText("Recorded deficiency A")).toBeNull();
 fireEvent.click(older());expect(selected()).toHaveAttribute("aria-label","Inspection 11");
 expect(panel()).toHaveTextContent("No checklist entries");
 fireEvent.click(screen.getByRole("tab",{name:"Renewals"}));
 expect(panel()).toHaveTextContent("RNW-A-FIRST");expect(panel()).not.toHaveTextContent("Recorded requirement A");
 fireEvent.click(newer());expect(panel()).toHaveTextContent("RNW-A-FIRST");
 expect(api.fetchSanitationInspections).toHaveBeenCalledTimes(1);
});
test("tab keyboard navigation and complete print evidence are independent of active tab",async()=>{
 render(<EstablishmentHistoryReport/>);await ready();select("1");
 const overview=screen.getByRole("tab",{name:"Overview"});overview.focus();
 fireEvent.keyDown(overview,{key:"ArrowRight"});expect(screen.getByRole("tab",{name:"Checklist"})).toHaveFocus();
 fireEvent.keyDown(document.activeElement,{key:"End"});expect(screen.getByRole("tab",{name:"Renewals"})).toHaveFocus();
 expect(screen.getByRole("tabpanel")).toHaveAttribute("tabindex","0");
 fireEvent.click(screen.getByRole("button",{name:"Print selected establishment"}));
 const print=document.querySelector("body > .establishment-history-print");
 expect(print).toHaveTextContent("Recorded checklist note A");expect(print).toHaveTextContent("Recorded deficiency A");expect(print).toHaveTextContent("RNW-A-FIRST");
 expect(print.querySelector('[role="tabpanel"]')).toBeNull();
 act(()=>window.dispatchEvent(new Event("afterprint")));
});
