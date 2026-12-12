# Certificate PDF templates and downloads

CodeAxis can use a designed, one-page PDF as the background for newly issued
certificates. Issuance stores a PDF and a high-quality JPG rendered from that
same final PDF. Existing issued files are not regenerated when a template is
edited, deactivated or replaced.

## Install and migrate

From the repository root, activate the project virtual environment and install
the pinned dependencies. PyMuPDF is used to rasterize the finished PDF:

```bash
source myenv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py check
```

The feature adds PyMuPDF (pinned in `requirements.txt`) and the additive
certificate-template migrations. It does not require new environment
variables.

## Upload and configure a template

1. Sign in as a **Super Administrator** or **Academic & Content Manager**.
2. Open **Certificate templates** in the content dashboard and choose **New
   certificate template**.
3. Enter a unique template code and the usual certificate details. Upload a
   single-page PDF no larger than 10 MB. The file must be a readable,
   unencrypted PDF with page dimensions no larger than 20 inches.
4. Configure the PDF font family (Helvetica, Times or Courier), style, base
   size and text color. The editor provides field-specific font sizes and
   alignment, plus X/Y positions for each dynamic field.
5. Configure logo, signature and QR positions and dimensions. Image positions
   and text coordinates are percentages measured from the page's top-left;
   image widths/heights are percentages of the page.
6. Save the template. Saving creates or updates a draft; it does not issue a
   certificate.

The supported PDF overlay fields are `{{student_name}}`, `{{program_name}}`,
`{{campaign_name}}`, `{{batch_name}}`, `{{duration}}`, `{{issue_date}}`, and
`{{certificate_number}}`. Existing certificate placeholders remain available
for the legacy text-based template configuration.

## Preview and activate

On the template detail page, use **Open sample PDF** to open a sample PDF and
**Open preview (JPG)** to view the sample image. These previews use sample
student data and do not create a certificate record or send a notification.
Adjust the layout and save again if needed.

Follow the existing template lifecycle controls on the detail page: submit for
review, approve, then activate. An active template is available to the
existing administrator issuance workflow. Deactivate or replace a template
through its lifecycle/editor; neither action changes certificates already
issued.

The renderer preserves the uploaded PDF page as the design background and
overlays the configured text, logo, signature and QR code. JPG files are
rendered from the final PDF at 300 DPI (with a pixel-area safety limit), so
they share the PDF's design and verification URL. Font choices currently use
the built-in Helvetica, Times and Courier families; custom font-file uploads
are not supported.

## Student certificates

After an administrator issues an eligible certificate, the student can open
**My certificates** in the student dashboard. Each issued certificate shows
its number and issue date, a preview, the existing QR verification access,
and separate **Download PDF** and **Download JPG** actions. Both generated
files are stored and reused rather than recreated on download.

Students can only preview and download certificates belonging to their own
student profile. The existing authorized administrator download remains
available. Public QR verification continues to use the existing verification
page; it does not expose the private certificate files.

Reissuance follows the existing workflow and creates a new certificate using
the selected active template. The old certificate and its PDF/JPG remain
unchanged in their historical record.

## Private media deployment

Certificate source templates and issued files are private media. Do not mount
or serve `MEDIA_ROOT` (or `/media/certificates/`) as a public web directory in
production. Store the media root in access-controlled storage and serve these
files only through CodeAxis's authenticated, permission-checked preview and
download views. Keep normal database/media backups and protect backup access
to the same standard as the source files.

## Focused verification

Run the relevant checks after installing and migrating:

```bash
python manage.py test certificates.tests
python manage.py test core.tests notifications.tests
python manage.py makemigrations --check --dry-run
python manage.py check
```

Tests cover PDF validation and previews, overlay configuration and image
placement, PDF/JPG output, ownership checks, historical file preservation,
issuance and notification compatibility.
