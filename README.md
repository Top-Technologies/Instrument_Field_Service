# Instrument Field Service Register

## Calibration reminders

Setting Last Calibration Date calculates Next Scheduled Calibration Date two years later. The daily **Instrument calibration reminders** scheduled action queues an email to the user who created the register. The first reminder becomes due five calendar months before the calculated date. Subsequent reminders are due 14 days after the last queued reminder.

Reminders continue until Calibration Status is set to Done, including after the scheduled date. Changing Last Calibration Date resets the reminder history for the new cycle. The creator must have an email address. Odoo's outgoing mail service must be configured.

## Finance

Set the system parameter `instrument_field_service.finance_email` to the Finance Department's email address. If it is unset, notifications go to internal users with invoicing access in the task's company. If no email addresses are available, the system logs a warning.

Completing a Field Service task or a Maintenance request queues a notification. Reopening and completing the record again queues another notification.

The Invoice tab supports uploading a reimbursement document and creating a linked draft customer invoice from a selected product and unit price. Users need invoicing access and the company must have accounting configured. Finance can review and post the draft in Accounting.

## Documents and parts

Upload multiple files under Installation Documents and use Preview to open browser-supported formats. The Pictures tab accepts multiple attachments. Spare part lines can be marked Used, Non Functional, or Returned. These statuses record the service outcome and do not move inventory.
