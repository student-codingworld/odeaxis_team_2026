# CodeAxis Login URLs

## Sign in

All six roles use the same sign-in page:

- [Sign in](http://127.0.0.1:8000/accounts/login/)

Enter the username and password for your account. CodeAxis redirects you to
the dashboard for the role assigned to that account; there are no separate
role-specific login pages.

## Role dashboards

You can also open your role's dashboard directly. If you are signed out, the
site will send you to sign in first. You must use an account with the matching
role to access each dashboard.

| Role | Dashboard |
| --- | --- |
| Super Administrator | [Super Administrator Dashboard](http://127.0.0.1:8000/super-admin-dashboard/) |
| Administrator | [Administrator Dashboard](http://127.0.0.1:8000/admin-dashboard/) |
| Internship Offer Manager | [Internship Offer Manager Dashboard](http://127.0.0.1:8000/internship_manager/) |
| Academic Content Manager | [Academic Content Manager Dashboard](http://127.0.0.1:8000/content-manager/) |
| Reporting & Audit Viewer | [Reports & Audit Dashboard](http://127.0.0.1:8000/reports-dashboard/) |
| Student | [Student Dashboard](http://127.0.0.1:8000/student-dashboard/) |

## Other account links

- [Forgot password](http://127.0.0.1:8000/accounts/password-reset/)
- [Django administration](http://127.0.0.1:8000/admin/) (requires an account with
  Django admin access)

## Using a deployed site

These links use the local development address. When using a deployed CodeAxis
site, replace `http://127.0.0.1:8000` with the site's base address. No code
changes are needed.
