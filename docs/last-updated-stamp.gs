/**
 * CareerLift: stamp last_updated when you edit tracking columns by hand.
 *
 * Paste this into Extensions > Apps Script in the Job Search spreadsheet and save.
 * It runs as a simple onEdit trigger, so it needs no extra permissions. Edits made
 * through the Sheets API (CareerLift itself, or the morning job import) do not
 * trigger it; CareerLift writes its own last_updated value when it updates a row.
 */
const CAREERLIFT_TABS = ["Claude daily job search", "ChatGPT daily job search"];
const CAREERLIFT_TRACKED = ["status", "applied_date", "referral_name"];

function onEdit(e) {
  const sheet = e.range.getSheet();
  if (!CAREERLIFT_TABS.includes(sheet.getName())) return;
  const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  const stampColumn = headers.indexOf("last_updated") + 1;
  if (!stampColumn) return;

  const firstColumn = e.range.getColumn();
  const lastColumn = e.range.getLastColumn();
  const touched = CAREERLIFT_TRACKED.some((name) => {
    const column = headers.indexOf(name) + 1;
    return column >= firstColumn && column <= lastColumn;
  });
  if (!touched) return;

  // Skip the header row; stamp every edited data row with the current UTC time.
  const firstRow = Math.max(e.range.getRow(), 2);
  const rows = e.range.getLastRow() - firstRow + 1;
  if (rows < 1) return;
  const stamp = new Date().toISOString();
  sheet.getRange(firstRow, stampColumn, rows, 1)
    .setNumberFormat("@")
    .setValues(Array.from({ length: rows }, () => [stamp]));
}
