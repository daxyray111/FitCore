# Deploy FitCore to Railway

## Steps (from your computer, using the command line)
1. Install Node.js, then the Railway tool: `npm i -g @railway/cli`
2. Unzip this project and open a terminal inside the `fitcore` folder.
3. Sign in and create the project: `railway login` then `railway init`
4. Create the service: `railway add --service fitcore`
5. Set your settings (use your own password):
   `railway variables --set "ADMIN_PASSWORD=choose-a-strong-one" --set "TZ=Africa/Nairobi" --set "DEMO_DATA=0"`
6. Add storage: `railway volume add --mount-path /data`
7. Deploy: `railway up`
8. Get your web address: `railway domain`

Sign in with your ADMIN_USERNAME (default **admin**) and the password from step 5.

## Variables
| Name | Meaning |
|---|---|
| ADMIN_USERNAME | Admin sign-in name, used on first start only (default `admin`) |
| ADMIN_NAME | Name shown on screen, used on first start only |
| ADMIN_PASSWORD | Admin password, used only when the database is first created (8+ characters) |
| TZ | Your gym's time zone, so "today" is correct |
| DEMO_DATA | `0` starts empty (plans only). Leave it out to get the sample gym |

## Keep in mind
- Run only one replica. Sessions are kept in memory and the database is a single file.
- A redeploy signs everyone out. Data stays on the volume.
- Download backups regularly (Export CSV on each page).
