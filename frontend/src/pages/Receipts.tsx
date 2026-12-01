import { useState } from "react";
import { useNavigate } from "react-router";
import { getPartnerships, listReceipts } from "../api";
import AddReceiptMenu from "../components/AddReceiptMenu";
import PhotoLink from "../components/PhotoLink";
import { addDays, money, shortDate, todayISO } from "../format";
import { useApi } from "../useApi";

const RANGES = { all: "All dates", "7": "Last 7 days", "30": "Last 30 days", "90": "Last 90 days" } as const;

export default function Receipts() {
  const navigate = useNavigate();
  const { data, error } = useApi("receipts", () => Promise.all([listReceipts(), getPartnerships()]));
  const [partnerId, setPartnerId] = useState("all");
  const [range, setRange] = useState<keyof typeof RANGES>("all");

  const [receipts, partnerships] = data ?? [[], []];
  const company = (id: string | null) =>
    id ? partnerships.find((p) => p.id === id)?.company ?? "Unknown partner" : "Not a partner";
  const since = range === "all" ? null : addDays(todayISO(), -Number(range));
  const shown = receipts
    .filter((r) => partnerId === "all" || r.partnership_id === partnerId)
    .filter((r) => !since || r.purchase_date >= since);

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Receipts</h1>
          <div className="toolbar">
            <select aria-label="Partner" value={partnerId} onChange={(e) => setPartnerId(e.target.value)}>
              <option value="all">All partners</option>
              {partnerships.map((p) => <option key={p.id} value={p.id}>{p.company}</option>)}
            </select>
            <select aria-label="Date" value={range} onChange={(e) => setRange(e.target.value as keyof typeof RANGES)}>
              {Object.entries(RANGES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
        </div>
        <AddReceiptMenu />
      </div>

      {error && <p className="banner error">Couldn't load receipts: {error}</p>}

      <div className="panel">
        <table className="table">
          <thead>
            <tr><th>Date</th><th>Partner</th><th>Vendor</th><th>Total</th><th>Photo</th><th>Logged by</th><th><span className="sr-only">Edit</span></th></tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr
                key={r.id}
                className={r.partnership_id ? "clickable" : ""}
                onClick={() => r.partnership_id && navigate(`/partnerships/${r.partnership_id}`)}
              >
                <td data-label="Date">{shortDate(r.purchase_date)}</td>
                <td data-label="Partner">{company(r.partnership_id)}</td>
                <td data-label="Vendor">{r.vendor}</td>
                <td data-label="Total">{money(r.amount, true)}</td>
                <td data-label="Photo">
                  {r.image_path && <PhotoLink receiptId={r.id} />}
                </td>
                {/* logged_by stays empty until sign-in is built (DEV_NO_AUTH). */}
<<<<<<< HEAD
                <td>{r.logged_by ? "Staff" : "Not recorded"}</td>
                <td className="row-actions">
                  <button
                    type="button"
                    className="icon-btn"
                    title="Edit receipt"
                    aria-label={`Edit receipt from ${r.vendor}`}
                    onClick={(e) => {
                      e.stopPropagation(); // the row itself opens the partnership
                      navigate(`/receipts/${r.id}/edit`);
                    }}
                  >
                    <PencilIcon />
                  </button>
                </td>
=======
                <td data-label="Logged by">{r.logged_by ? "Staff" : "Not recorded"}</td>
>>>>>>> origin/main
              </tr>
            ))}
            {data && shown.length === 0 && <tr><td colSpan={7} className="empty">No receipts match these filters.</td></tr>}
            {!data && !error && <tr><td colSpan={7} className="empty">Loading…</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

function PencilIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 20h9" />
      <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
    </svg>
  );
}
