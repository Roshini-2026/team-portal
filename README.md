# Simple Team Portal

A small internal portal with Admin and Team Member accounts, group chat, admin-to-member private chat, file sharing and monthly attendance CSV exports. It uses Flask and JSON files; no database is required.

## 1. Requirements
- Python 3.10 or newer
- Windows / VS Code

## 2. Install (CMD)
```cmd
cd team_portal
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## 3. Start
```cmd
python app.py
```
Open http://127.0.0.1:5000

Default first-time admin login:
- Username: `admin`
- Password: `Admin@123`

Change the default password before using the portal. For a custom initial admin account, set environment variables before first run:
```cmd
set ADMIN_USERNAME=youradmin
set ADMIN_PASSWORD=your-strong-password
set SECRET_KEY=replace-with-a-long-random-secret
python app.py
```
The first admin is created once. Changing these environment variables later does not change an existing admin account.

## 4. Use
1. Log in as admin.
2. Add team members with a name, username and unique 5-digit PIN.
3. Create groups and select their members.
4. Admin can open any group or use **Private chat** beside an employee.
5. Members see only their assigned groups.
6. Use Attendance to view a month and download its CSV report.

## Notes and limitations
- Data is stored in `data/*.json`; uploaded files are stored in `uploads/`.
- Back up both folders regularly. Do not manually edit JSON while the app is running.
- The portal is intended as a small internal prototype. JSON storage is not suitable for multiple server processes or heavy concurrent use.
- Five-digit PINs are weak passwords. Use this only on a trusted internal network, limit access to the portal, and consider stronger passwords before production use.
- Set a private `SECRET_KEY` before deployment. Do not expose Flask's development server directly to the public internet.
- Login/logout times use the server's local timezone. If a user closes the browser without logging out, their logout time remains "Not recorded"; the app does not guess it.
- File uploads are limited to 10 MB and a small allowlist of common document/image/archive types.
