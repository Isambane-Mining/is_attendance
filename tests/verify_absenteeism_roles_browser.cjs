/* Verify actual LAB role sessions, scoped search/report APIs, and registered page assets. */
const {chromium}=require('../../raven/node_modules/playwright');
const fs=require('fs');const assert=require('node:assert/strict');
(async()=>{
 const auth=JSON.parse(fs.readFileSync(process.env.ABSENTEEISM_AUTH));
 const browser=await chromium.launch({headless:true,args:['--no-sandbox','--host-resolver-rules=MAP juan.isambane.co.za 127.0.0.1','--no-proxy-server']});
 try {
  for(const role of ['supervisor','management']) {
   const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1400,height:950}});
   await ctx.addCookies([{name:'sid',value:auth[role+'_sid'],domain:'juan.isambane.co.za',path:'/',secure:true,httpOnly:true}]);
   const page=await ctx.newPage();const errors=[],failed=[],serverErrors=[];
   page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
   page.on('requestfailed',r=>failed.push({url:r.url(),error:r.failure().errorText}));
   page.on('response',r=>{if(r.status()>=500)serverErrors.push({url:r.url(),status:r.status()});});
   await page.goto('https://juan.isambane.co.za/desk/employee-absenteeism-console',{waitUntil:'domcontentloaded',timeout:60000});
   await page.waitForFunction(()=>$('.ea-module').data('absenteeism')?.rows.length,{},{timeout:60000});
   const state=await page.evaluate(async()=>{const ea=$('.ea-module').data('absenteeism');await ea.ready;return {can_capture:ea.permissions.can_capture,can_write:ea.permissions.can_write,dirty:ea.dirty,reportVisible:!document.querySelector('.ea-report').hidden,saveDisabled:document.querySelector('.ea-save').disabled,renderer:typeof is_attendance.render_absenteeism,page:frappe.get_route()};});
   assert.equal(state.can_capture,role==='supervisor');assert.equal(state.can_write,role==='supervisor');assert.equal(state.dirty,false);assert.equal(state.saveDisabled,role!=='supervisor');assert.equal(state.renderer,'function');assert.equal(state.reportVisible,role==='management');
   await page.locator('a.item-anchor[href$="/employee-absenteeism-console"]').click();
   await page.waitForFunction(()=>!!$('.ea-module').data('absenteeism'));
   const site=await page.evaluate(async()=>{const ea=$('.ea-module').data('absenteeism');return await ea.call('site_query',{doctype:'Branch',txt:'',searchfield:'name',start:0,page_len:50});});assert.deepEqual(site,[['Koppie']]);
   if(role==='supervisor') {
    // Exercise actual employee autocomplete and server-side validation as a supervisor.
    const input=page.locator('.ea-employees input[data-fieldname="employee"]').first();await input.fill('a');
    await page.locator('[role="option"]').first().waitFor();await page.locator('[role="option"]').first().click();
    assert(await page.evaluate(()=>!!$('.ea-module').data('absenteeism').rows[0].controls.employee.get_value()));
    await page.waitForFunction(()=>!!$('.ea-module').data('absenteeism').rows[0].controls.employee_name.get_value());
    assert(await page.evaluate(()=>$('.ea-module').data('absenteeism').rows[0].controls.employee_name.df.read_only));
    await page.locator('[data-tab="report"]').click();
   }
   await page.evaluate(async name=>{const ea=$('.ea-module').data('absenteeism');await ea.reset();ea.open(name);},auth.fixture_name);
   await page.waitForFunction(name=>{const ea=$('.ea-module').data('absenteeism');return ea.doc?.name===name&&!ea.loading;},auth.fixture_name,{timeout:15000});
   assert.equal(await page.evaluate(()=>$('.ea-module').data('absenteeism').rows.length),1);
   await page.locator('[data-tab="report"]').click();
   // Expected permission denial is checked through HTTP explicitly, not ignored in console logs.
   const denied=await ctx.request.post('https://juan.isambane.co.za/api/method/is_attendance.controllers.absenteeism.generate_report',{headers:{'X-Frappe-CSRF-Token':await page.evaluate(()=>frappe.csrf_token)},form:{from_date:'2098-12-02',to_date:'2098-12-02',site:'Bankfontein'}});
   assert.equal(denied.status(),403);
   const body=await denied.json();assert.equal(body.exc_type,'PermissionError');
   const token=await page.evaluate(()=>frappe.csrf_token);
   const allowed=await ctx.request.get('https://juan.isambane.co.za/api/method/is_attendance.controllers.absenteeism.generate_report',{headers:{'X-Frappe-CSRF-Token':token},params:{from_date:'2098-12-02',to_date:'2098-12-02',site:'Koppie'}});
   assert.equal(allowed.status(),200);assert(Array.isArray((await allowed.json()).message.reports));
   await page.evaluate(async()=>{const ea=$('.ea-module').data('absenteeism');await ea.filters.from_date.set_value('2098-11-01');await ea.filters.to_date.set_value('2098-11-01');});
   await page.locator('.ea-generate').click();await page.locator('.ea-results').getByText('No absenteeism submissions match these filters.',{exact:true}).waitFor();
   // Sidebar registration is visible to both roles and routes to the Page.
   assert(await page.locator('a.item-anchor[href$="/employee-absenteeism-console"]').count()>=1,'Attendance sidebar exposes the registered page');
   assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);assert.deepEqual(serverErrors,[]);
   console.log(`PASS ${role}: registered page + renderer load, correct read/write controls, scoped selectors/report API, forbidden site returns 403; zero console errors, failed network requests or HTTP 5xx.`);
   await ctx.close();
  }
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
