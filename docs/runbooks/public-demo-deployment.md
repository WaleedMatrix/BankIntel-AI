# Deploy the recorded portfolio demo on Vercel

The public artifact is a static export of the six recorded views. The private live service uses a separate local build and an operator-owned profile. The GitHub repository remains private. Production URL and deployed commit are pending owner setup and verification.

## Build and verify locally

Use Node.js 22.17.1 and npm 10.9.2. Run from the repository checkout.

```powershell
cd apps/web
npm ci
$env:BANKINTEL_PUBLIC_DEMO = '1'
$env:NEXT_TELEMETRY_DISABLED = '1'
npm run build
python -m http.server 3417 --bind 127.0.0.1 --directory out
```

Open `http://127.0.0.1:3417`. Stop the preview server before running Playwright because Playwright starts its own server. From the same directory and with the same public build flag, set `BANKINTEL_SCREENSHOTS` to a scratch directory and run `npm test`. Use `npx playwright install chromium` to provision Chromium or set `BANKINTEL_BROWSER=msedge` when local Edge is available.

The build rejects live API configuration in public mode and requires public mode in Vercel. The exported `out` directory serves static pages and assets. It has no FastAPI connection, session endpoint, workflow submission endpoint, review endpoint, or server-side model runtime. Direct requests to those paths must return an unavailable route or method. [Recorded-only export decision](../adr/0028-recorded-only-public-export.md) · [Next.js static exports](https://nextjs.org/docs/app/guides/static-exports)

## Owner setup

1. Commit the reviewed release changes on `enterprise-frotend` and open the release PR against `main`. Check the merged candidate's actual hosted workflow and source review before promoting it. [Release PR draft](../release/v1.0.0-pr.md)
2. In Vercel, select **Add New → Project** and authorize GitHub access to the specific private repository. Use the owner's eligible free account. If the hosting configuration requires a paid plan, leave deployment pending.
3. Select **Next.js** as the framework preset. Use `apps/web` for Root Directory, **22.x** for Node.js, `npm ci` for Install Command, `npm run build` for Build Command, and `out` for Output Directory. Enable the Vercel system environment variables so the Open Graph image resolves to the actual host. [Vercel project settings](https://vercel.com/docs/project-configuration/general-settings)
4. Set `BANKINTEL_PUBLIC_DEMO=1` and `NEXT_TELEMETRY_DISABLED=1` for Preview and Production. Leave live API, database, reviewer, model and private-profile variables unset. Preview the candidate commit first.
5. Set Production Branch to `main`. Deploy the integrated commit only after its required checks pass and the owner approves promotion. Copy the actual HTTPS URL and Git SHA from the deployment details. [Vercel Git integration](https://vercel.com/docs/git)

## Verify the released deployment

From `apps/web`, set `BANKINTEL_DEPLOYED_DEMO_URL` to the verified HTTPS URL and set `BANKINTEL_SCREENSHOTS` to a scratch directory. Run `npm test` with Playwright's fresh browser contexts. Set `BANKINTEL_BROWSER=msedge` when using local Edge. The test runner uses the configured deployed URL and does not start a local server.

Check all six routes, citations, customer and policy selectors, charts, agent playback, demo review, both themes, command search and desktop/mobile navigation. Check the deployment outputs for static files only and compare the deployed SHA with the intended integrated commit. Confirm there are no credential values in HTML, RSC payloads or downloadable JavaScript. Check direct GET and POST calls to the unavailable live paths. Verify the social preview before adding the URL to the README or release notes. If a check fails, keep the previous validated deployment selected.
