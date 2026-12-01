import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { getPartnerships, getReceipt, updateReceipt, type LineItem, type Partnership } from "../api";
import PhotoLink from "../components/PhotoLink";

// Dropdown value for receipts that don't count toward any partnership (same as the capture form).
const NON_PARTNER = "none";

/** Correct a saved receipt: partner, vendor, date, total, units, event and line items. */
export default function EditReceipt() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [partnerships, setPartnerships] = useState<Partnership[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [hasPhoto, setHasPhoto] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [partnershipId, setPartnershipId] = useState("");
  const [vendor, setVendor] = useState("");
  const [date, setDate] = useState("");
  const [amount, setAmount] = useState("");
  const [units, setUnits] = useState("");
  const [event, setEvent] = useState("");
  const [items, setItems] = useState<LineItem[]>([]);

  useEffect(() => {
    Promise.all([getReceipt(id), getPartnerships()])
      .then(([r, ps]) => {
        setPartnerships(ps);
        setPartnershipId(r.partnership_id ?? NON_PARTNER);
        setVendor(r.vendor);
        setDate(r.purchase_date);
        setAmount(r.amount.toFixed(2));
        setUnits(r.units != null ? String(r.units) : "");
        setEvent(r.event ?? "");
        setItems(r.line_items ?? []);
        setHasPhoto(!!r.image_path);
        setLoaded(true);
      })
      .catch((e: Error) => setError(e.message));
  }, [id]);

  const selected = partnerships.find((p) => p.id === partnershipId);
  const updateItem = (i: number, patch: Partial<LineItem>) =>
    setItems((prev) => prev.map((it, idx) => (idx === i ? { ...it, ...patch } : it)));

  async function onSave() {
    const amt = Number(amount);
    if (!vendor.trim()) return setError("Vendor is required.");
    if (!date) return setError("Enter the purchase date.");
    if (!amount || Number.isNaN(amt)) return setError("Enter the total amount.");
    setError(null);
    setSaving(true);
    try {
      await updateReceipt(id, {
        partnership_id: partnershipId === NON_PARTNER ? null : partnershipId,
        vendor: vendor.trim(),
        purchase_date: date,
        amount: amt,
        // Units only count for unit-based deals; drop them if the partner changed to a spend deal.
        units: selected?.commitment_type === "units" && units ? Number(units) : null,
        event: event.trim() || null,
        line_items: items.filter((i) => i.description.trim()),
      });
      navigate("/receipts");
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }

  if (!loaded) {
    return error ? (
      <p className="banner error">Couldn't load this receipt: {error} <Link to="/receipts">Back</Link></p>
    ) : (
      <p className="loading">Loading…</p>
    );
  }

  return (
    <div className="container">
      <section className="card form">
        <div className="review-head">
          <div>
            <h2>Edit receipt</h2>
            {hasPhoto && <PhotoLink receiptId={id} />}
          </div>
        </div>
        {error && <p className="banner error">{error}</p>}

        <label>
          Partnership *
          <select value={partnershipId} onChange={(e) => setPartnershipId(e.target.value)}>
            {partnerships.length > 0 && (
              <optgroup label="Partnerships">
                {partnerships.map((p) => <option key={p.id} value={p.id}>{p.company}</option>)}
              </optgroup>
            )}
            <optgroup label="Other">
              <option value={NON_PARTNER}>Not a partner purchase</option>
            </optgroup>
          </select>
        </label>
        <label>
          Vendor *
          <input value={vendor} onChange={(e) => setVendor(e.target.value)} />
        </label>
        <div className="row">
          <label>
            Date *
            <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          </label>
          <label>
            Total $ *
            <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
        </div>
        <div className="row">
          {selected?.commitment_type === "units" && (
            <label>
              Units
              <input inputMode="decimal" value={units} onChange={(e) => setUnits(e.target.value)} />
            </label>
          )}
          <label>
            Trip / event
            <input value={event} onChange={(e) => setEvent(e.target.value)} placeholder="optional" />
          </label>
        </div>

        <fieldset>
          <legend>Line items</legend>
          {items.length === 0 && <p className="muted small">No line items.</p>}
          {items.map((it, i) => (
            <div className="item" key={i}>
              <input value={it.description} onChange={(e) => updateItem(i, { description: e.target.value })} placeholder="Item" aria-label="Item" />
              <input
                inputMode="decimal"
                value={it.amount ?? ""}
                onChange={(e) => updateItem(i, { amount: e.target.value === "" ? null : Number(e.target.value) })}
                placeholder="$"
                aria-label="Item amount"
              />
              <button className="icon" onClick={() => setItems(items.filter((_, idx) => idx !== i))} aria-label="Remove item">
                ✕
              </button>
            </div>
          ))}
          <button className="link" onClick={() => setItems([...items, { description: "", amount: null }])}>
            + Add item
          </button>
        </fieldset>

        <div className="actions">
          <button className="primary" onClick={onSave} disabled={saving}>
            {saving ? "Saving…" : "Save changes"}
          </button>
          <button className="secondary" onClick={() => navigate("/receipts")} disabled={saving}>
            Cancel
          </button>
        </div>
      </section>
    </div>
  );
}
