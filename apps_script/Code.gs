/**
 * utilauto: adds bill rows to the "Log" tab of the Alcester Utilities Log sheet.
 *
 * Setup (once):
 *  1. Open the sheet > Extensions > Apps Script. Replace the code with this file. Save.
 *  2. Project Settings (gear) > Script Properties > Add property:
 *       UTILAUTO_TOKEN = <the token scripts/install.sh printed>
 *  3. Deploy > New deployment > type "Web app".
 *       Execute as: Me.   Who has access: Anyone.
 *     Authorize when asked, then copy the Web app URL into config.toml [sheets] web_app_url.
 *  After editing this code later: Deploy > Manage deployments > Edit > Version: New version.
 *
 * Columns: A Year | B Utility | C Period start | D Period end | E Bill amount | F Adjustment |
 *          G Adjustment note | H House amount | I Split % | J Jacob share | K Statement |
 *          L Draft created | M Source | N Notes
 */
var SHEET_NAME = 'Log';

function doPost(e) {
  try {
    var req = JSON.parse(e.postData.contents);
    var expected = PropertiesService.getScriptProperties().getProperty('UTILAUTO_TOKEN');
    if (!expected || req.token !== expected) return reply_({ ok: false, error: 'bad token' });

    var lock = LockService.getDocumentLock();
    lock.waitLock(30000);
    try {
      return reply_(addRow_(req));
    } finally {
      lock.releaseLock();
    }
  } catch (err) {
    return reply_({ ok: false, error: String(err) });
  }
}

function addRow_(req) {
  var sheet = SpreadsheetApp.getActive().getSheetByName(SHEET_NAME);
  if (!sheet) return { ok: false, error: 'no tab named ' + SHEET_NAME };

  var last = sheet.getLastRow();
  if (last >= 2) {
    var existing = sheet.getRange(2, 1, last - 1, 14).getValues();
    for (var i = 0; i < existing.length; i++) {
      var r = existing[i];
      var sameSource = req.source && r[12] === req.source;
      var samePeriod = req.period_end && r[1] === req.utility && r[3] instanceof Date &&
        Utilities.formatDate(r[3], Session.getScriptTimeZone(), 'yyyy-MM-dd') === req.period_end;
      if (sameSource || samePeriod) return { ok: true, status: 'exists', row: i + 2 };
    }
  }

  var n = last + 1;
  var row = [
    '=YEAR(D' + n + ')',
    req.utility,
    req.period_start ? toDate_(req.period_start) : '',
    req.period_end ? toDate_(req.period_end) : '',
    (req.amount === null || req.amount === undefined) ? '' : Number(req.amount),
    0,
    req.adjustment_note || '',
    '=E' + n + '+F' + n,
    Number(req.split || 0.35),
    '=H' + n + '*I' + n,
    req.statement || '',
    '',
    req.source || '',
    req.notes || ''
  ];
  if (!req.period_end && req.bill_date) row[0] = Number(req.bill_date.slice(0, 4));
  sheet.getRange(n, 1, 1, row.length).setValues([row]);
  if (n > 2) {
    sheet.getRange(n - 1, 1, 1, row.length).copyTo(
      sheet.getRange(n, 1, 1, row.length), SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
  }
  return { ok: true, status: 'added', row: n };
}

function toDate_(iso) {
  var p = iso.split('-');
  return new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
}

function reply_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
