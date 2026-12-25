import base from "../playwright.config";
// The page tests need no reference from Python, and the page is built already.
export default { ...base, testDir: "../tests", globalSetup: undefined, reporter: "list" };
