/* LAB-only browser acceptance. Temporary future-dated submissions are removed in finally.
 * ABSENTEEISM_AUTH is a private JSON session file; credentials are never printed. */
const {chromium} = require('../../raven/node_modules/playwright');
const assert = require('node:assert/strict');
const fs = require('fs');
(async () => {
 assert(process.env.ABSENTEEISM_AUTH, 'Set ABSENTEEISM_AUTH');
 const browser = await chromium.launch({headless: true, args: ['--no-sandbox', '--host-resolver-rules=MAP juan.isambane.co.za 127.0.0.1', '--no-proxy-server']});
 let page, savedName;
 try {
  const context = await browser.newContext({ignoreHTTPSErrors: true, viewport: {width:1500,height:1000}, acceptDownloads:true});
  await context.addCookies([{name:'sid',value:JSON.parse(fs.readFileSync(process.env.ABSENTEEISM_AUTH)).sid,domain:'juan.isambane.co.za',path:'/',secure:true,httpOnly:true}]);
  page = await context.newPage();
  const errors=[]; page.on('pageerror', e=>errors.push(e.message));
  await page.goto('https://juan.isambane.co.za/desk/employee-absenteeism-console',{waitUntil:'domcontentloaded',timeout:60000});
  await page.waitForFunction(()=>$('.ea-module').data('absenteeism')?.rows.length);
  await page.evaluate(async()=>{window.ea=$('.ea-module').data('absenteeism');await ea.ready;});
  assert.equal(await page.evaluate(()=>ea.dirty), false, 'New form is clean');
  const emps=await page.evaluate(async()=>await frappe.db.get_list('Employee',{filters:{branch:'Koppie'},fields:['name','employee_name'],limit:3}));
  assert.equal(emps.length,3);
  // Actual Link autocomplete uses existing Employee identities.
  const employeeInput=page.locator('.ea-employees input[data-fieldname="employee"]').first();
  await employeeInput.fill(emps[0].name);
  await page.locator('[role="option"]').first().waitFor();
  await page.locator('[role="option"]').first().click();
  await page.evaluate(async(emps)=>{
   await ea.controls.site.set_value('Koppie');await ea.controls.date.set_value('2098-12-02');await ea.controls.shift.set_value('Day');
   await ea.controls.supervisor.set_value(emps[0].name);await ea.controls.controller.set_value(emps[1].name);
   await ea.rows[0].controls.absence_type.set_value('Sick Leave');await ea.rows[0].controls.remarks.set_value('Medical certificate pending');
  },emps);
  await page.locator('.ea-add').click();
  await page.evaluate(async()=>await ea.rows[1].controls.employee.set_value(ea.rows[0].controls.employee.get_value()));
  await page.getByText('This employee is already in the submission.',{exact:true}).waitFor();
  assert.equal(await page.evaluate(()=>ea.rows[1].controls.employee.get_value()), '');
  await page.locator('.modal:visible .btn-modal-close').click();
  await page.evaluate(async e=>{await ea.rows[1].controls.employee.set_value(e);await ea.rows[1].controls.absence_type.set_value('Absent Without Notice');await ea.rows[1].controls.remarks.set_value('Not reported');},emps[1].name);
  await page.route('**/api/method/is_attendance.controllers.absenteeism.save_submission', async route=>{await new Promise(resolve=>setTimeout(resolve,1000));await route.continue();});
  await page.locator('.ea-save').click();
  const locked = await page.evaluate(()=>document.querySelector('.ea-new').disabled && Array.from(document.querySelectorAll('.ea-capture input,.ea-capture select,.ea-capture textarea')).every(input=>input.disabled));
  await page.waitForFunction(()=>!!ea.doc?.name && !ea.dirty);
  savedName=await page.evaluate(()=>ea.doc.name);
  assert(locked,'Saving must lock inputs and New/Open actions until the response arrives');
  await page.unroute('**/api/method/is_attendance.controllers.absenteeism.save_submission');
  await page.waitForFunction(()=>!!ea.doc?.name && !ea.dirty);
  savedName=await page.evaluate(()=>ea.doc.name);
  assert.equal(await page.evaluate(()=>ea.doc.total_absent),2);
  await page.evaluate(async()=>{await ea.rows[1].controls.remarks.set_value('Updated remarks');});
  await page.locator('.ea-save').click();
  await page.waitForFunction(()=>!ea.dirty && ea.doc.absent_employees[1].remarks==='Updated remarks');
  await page.locator('.ea-new').click();
  await page.waitForFunction(()=>!ea.doc && !ea.dirty);
  await page.evaluate(async()=>{await ea.controls.site.set_value('Koppie');await ea.controls.date.set_value('2098-12-02');await ea.controls.shift.set_value('Day');});
  await page.getByText('Open Existing Submission',{exact:true}).waitFor();
  await page.getByText('Open Existing Submission',{exact:true}).click();
  await page.getByText('Discard unsaved changes?',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Yes',exact:true}).click();
  await page.waitForFunction(name=>ea.doc?.name===name && !ea.dirty,savedName);
  assert.equal(await page.evaluate(()=>ea.rows.length),2);
  await page.screenshot({path:'/tmp/absenteeism-capture.png',fullPage:true});
  await page.locator('[data-tab="report"]').click();
  await page.evaluate(async()=>{for (const [key,value] of Object.entries({site:'Koppie',from_date:'2098-12-02',to_date:'2098-12-02',shift:'Day'})) await ea.filters[key].set_value(value);});
  await page.locator('.ea-generate').click();
  await page.locator('.ea-sheet canvas').waitFor();
  assert.equal(await page.locator('.ea-sheet canvas').count(),1);
  const pixels=await page.locator('.ea-sheet canvas').evaluate(canvas=>({width:canvas.width,height:canvas.height,header:Array.from(canvas.getContext('2d').getImageData(5,5,1,1).data),label:canvas.getAttribute('aria-label')}));
  assert.equal(pixels.width,1800);assert(pixels.height>800);assert.deepEqual(pixels.header,[29,71,112,255]);assert(pixels.label.includes('Total absent: 2'));
  const downloadPromise=page.waitForEvent('download');await page.getByText('Download PNG',{exact:true}).click();const download=await downloadPromise;
  await download.saveAs('/tmp/absenteeism-report.png');
  const buffer=fs.readFileSync('/tmp/absenteeism-report.png');assert.equal(buffer.subarray(1,4).toString(),'PNG');assert.equal(buffer.readUInt32BE(16),1800);
  await page.screenshot({path:'/tmp/absenteeism-report-preview.png',fullPage:true});
  // Print a report-only document. Intercept print invocation so headless has no dialog.
  await context.addInitScript(()=>{window.print=()=>{window.__printed=true;};});
  const popupPromise=page.waitForEvent('popup');await page.getByText('Print',{exact:true}).click();const popup=await popupPromise;
  await popup.waitForFunction(()=>window.__printed===true);assert.equal(await popup.locator('img').count(),1);assert.equal(await popup.locator('.ea-module').count(),0);await popup.close();
  // Long remarks and pagination render without clipping or losing employee rows.
  const multi=await page.evaluate(()=>{const report={name:'RENDER-TEST',site:'Koppie',date:'2098-12-02',shift:'Night',supervisor_name:'Supervisor',controller_name:'Controller',captured_by:'Test',total_absent:23,absent_employees:Array.from({length:23},(_,i)=>({employee_name:'Employee '+i,absence_type:'Family Responsibility Leave',remarks:'Long remark '.repeat(80)}))};const canvases=is_attendance.render_absenteeism(report,'2098-12-02 12:00');return canvases.map(c=>({width:c.width,height:c.height,label:c.getAttribute('aria-label')}));});
  assert(multi.length>=2);assert(multi.map(c=>c.label).join(';').includes('Employee 22:'));assert(multi.every(c=>c.height<=2400));
  await page.evaluate(async()=>{await ea.filters.shift.set_value('Night');});await page.locator('.ea-generate').click();
  await page.getByText('No absenteeism submissions match these filters.',{exact:true}).waitFor();assert.equal(await page.locator('canvas').count(),0);
  await page.setViewportSize({width:390,height:844});await page.locator('[data-tab="capture"]').click();
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
  await page.screenshot({path:'/tmp/absenteeism-mobile.png',fullPage:true});
  assert.deepEqual(errors,[]);
  console.log('PASS LAB browser: Link search, two-employee capture, duplicate row, save/edit/reopen, existing-submission prompt, filters, PNG dimensions/pixels, print, long remarks/pagination, empty report, responsive layout, no JavaScript errors.');
 } finally {
  if (page) {await page.screenshot({path:'/tmp/absenteeism-browser-last.png',fullPage:true});}
  if (page && savedName) {
   await page.evaluate(async name=>{await frappe.call({method:'frappe.client.delete',args:{doctype:'Employee Absenteeism',name}});},savedName);
  }
  await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
