// Makes a PDF of a report in docs/reports, next to its HTML file:
//   node scripts/build_report.js docs/reports/2027-01/release-notes.html
// Needs Playwright with Chromium: npm install -g playwright && playwright install chromium
const path = require("path");
const { pathToFileURL } = require("url");
const { chromium } = require("playwright");

async function main() {
    if (!process.argv[2]) throw new Error("Give the HTML file of the report");
    const source = path.resolve(process.argv[2]);
    const target = source.replace(/\.html$/, "") + ".pdf";
    const browser = await chromium.launch();
    try {
        const page = await browser.newPage();
        await page.goto(pathToFileURL(source).href);
        await page.evaluate(() => document.fonts.ready);
        await page.pdf({
            path: target,
            preferCSSPageSize: true,
            printBackground: true,
            tagged: true,
        });
    } finally {
        await browser.close();
    }
    console.log(target);
}

main().catch((error) => {
    console.error(error.message);
    process.exit(1);
});
