# Email settings for the EHR app (example).
#
# 1. Copy this file:   Copy-Item mail-settings.example.ps1 mail-settings.ps1
# 2. In mail-settings.ps1, replace PUT-APP-PASSWORD-HERE with the Google app password
#    (16 lowercase letters, no spaces). Ask the team; it is shared privately.
# 3. Load the settings and start the app in the same terminal:
#       . .\mail-settings.ps1
#       python app.py
#
# mail-settings.ps1 is ignored by Git. Never commit the real app password.

$env:SMTP_HOST = "smtp.gmail.com"
$env:SMTP_PORT = "587"
$env:SMTP_USER = "ehr.team.thd@gmail.com"
$env:SMTP_PASS = "PUT-APP-PASSWORD-HERE"
$env:MAIL_FROM = "ehr.team.thd@gmail.com"
