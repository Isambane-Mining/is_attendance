/* Reuse report acceptance for actual scoped supervisor and management sessions. */
require('./verify_absenteeism_browser.cjs').runReportBrowser(['supervisor','management','control'])
 .catch(e=>{console.error(e);process.exitCode=1;});
