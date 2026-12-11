/* LAB report-only console acceptance. Private sessions and temporary fixtures only. */
const {chromium} = require('../../raven/node_modules/playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const api = 'is_attendance.controllers.absenteeism.';
async function runReportBrowser(roles = ['admin']) {
 const auth = JSON.parse(fs.readFileSync(process.env.ABSENTEEISM_AUTH));
 const browser = await chromium.launch({headless:true,args:['--no-sandbox','--host-resolver-rules=MAP juan.isambane.co.za 127.0.0.1','--no-proxy-server']});
 try {
  for (const role of roles) {
   const context = await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1500,height:1000},acceptDownloads:true});
   await context.addCookies([{name:'sid',value:auth[role==='admin'?'sid':role+'_sid'],domain:'juan.isambane.co.za',path:'/',secure:true,httpOnly:true}]);
   const page = await context.newPage(); const errors=[],failed=[],serverErrors=[],created=[];
   page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
   page.on('requestfailed',r=>failed.push(r.url()));page.on('response',r=>{if(r.status()>=500)serverErrors.push(r.url());});
   const setFilters = async values => page.evaluate(async values=>{
    const ea=$('.ea-module').data('absenteeism');for(const [k,v] of Object.entries(values))await ea.filters[k].set_value(v);
   },values);
   const generate = async () => {await page.locator('.ea-generate').click();await page.waitForFunction(()=>!document.querySelector('.ea-generate').disabled);};
   try {
    await page.goto('https://juan.isambane.co.za/desk/employee-absenteeism-console',{waitUntil:'domcontentloaded',timeout:60000});
    await page.waitForFunction(()=>!!$('.ea-module').data('absenteeism'));
    await page.evaluate(async()=>await $('.ea-module').data('absenteeism').ready);
    assert.equal(await page.locator('.ea-tabs,.ea-tab,[role="tablist"],.ea-capture,.ea-new,.ea-existing,.ea-load,.ea-employees,.ea-personnel,.ea-save,.ea-add').count(),0,'No tabs or capture controls may remain');
    assert(await page.locator('.ea-report').isVisible(),'Report opens immediately for every role');
    assert.deepEqual(await page.evaluate(()=>Object.keys($('.ea-module').data('absenteeism').filters)),['site','from_date','to_date','shift']);
    assert(await page.evaluate(()=>{const r=document.querySelector('.ea-report').getBoundingClientRect();const p=document.querySelector('.ea-module').getBoundingClientRect();return r.width>=p.width-50;}),'Report uses the available width');
    assert.equal(await page.evaluate(()=>typeof is_attendance.render_absenteeism),'function');
    await setFilters({site:'Koppie',from_date:'2098-12-03',to_date:'2098-12-03',shift:'Day'});
    // Actual Site Link autocomplete stays scoped to the user's assigned branches.
    const siteInput=page.locator('.ea-filters input[data-fieldname="site"]');await siteInput.fill('Kopp');
    const option=page.locator('[role="option"]').filter({hasText:'Koppie'}).first();await option.waitFor();await option.click();
    await generate();assert.equal(await page.locator('.ea-sheet canvas').count(),1);
    const image=await page.locator('.ea-sheet canvas').evaluate(c=>({width:c.width,height:c.height,label:c.getAttribute('aria-label'),pixel:Array.from(c.getContext('2d').getImageData(5,5,1,1).data)}));
    assert.equal(image.width,1800);assert(image.height<=2400);assert(image.label.includes('Total absent: 1'));assert.deepEqual(image.pixel,[29,71,112,255]);
    let downloading=page.waitForEvent('download');await page.getByRole('button',{name:'Download PNG',exact:true}).click();let download=await downloading;
    assert.equal(download.suggestedFilename(),auth.fixture_name+'-1.png');const pngPath='/tmp/absenteeism-report-only-'+role+'.png';await download.saveAs(pngPath);
    const png=fs.readFileSync(pngPath);assert.equal(png.subarray(1,4).toString(),'PNG');assert.equal(png.readUInt32BE(16),1800);
    await context.addInitScript(()=>{window.print=()=>{window.__printed=true;};});
    let popping=page.waitForEvent('popup');await page.getByRole('button',{name:'Print',exact:true}).click();let popup=await popping;
    await popup.waitForFunction(()=>window.__printed===true);assert.equal(await popup.locator('img').count(),1);assert.equal(await popup.locator('.ea-module').count(),0);await popup.close();
    await page.getByRole('button',{name:'Open Submission',exact:true}).click();
    await page.waitForFunction(name=>cur_frm?.doctype==='Employee Absence'&&cur_frm.doc.name===name,auth.fixture_name);
    assert.deepEqual(await page.evaluate(()=>frappe.get_route().slice(0,3)),['Form','Employee Absence',auth.fixture_name]);
    assert.equal(await page.evaluate(()=>!!cur_frm.perm[0].write),role!=='management','Standard-form editing permissions unchanged');
    assert(await page.evaluate(()=>!!cur_frm.doc.supervisor_name&&!!cur_frm.doc.controller_name&&!!cur_frm.doc.absent_employees[0].employee_name));
    const standardPrint=await context.request.get('https://juan.isambane.co.za/printview',{params:{doctype:'Employee Absence',name:auth.fixture_name,format:'Employee Absence WhatsApp',no_letterhead:'1'}});
    assert.equal(standardPrint.status(),200);assert((await standardPrint.text()).includes('Operator Availability'));
    // Standard form Report button preserves the selected record's site/date/shift.
    const reportResponse=page.waitForResponse(r=>r.url().includes(api+'generate_report'));
    await page.getByRole('button',{name:'Report',exact:true}).click();await reportResponse;
    await page.waitForFunction(()=>!document.querySelector('.ea-generate')?.disabled);
    await page.waitForFunction(()=>frappe.get_route()[0]==='employee-absenteeism-console'&&document.querySelector('.ea-sheet canvas'));
    assert.equal(await page.locator('.ea-capture').count(),0);
    await setFilters({shift:'Night'});await generate();assert.equal(await page.locator('.ea-sheet canvas').count(),0);
    await page.getByText('No absenteeism submissions match these filters.',{exact:true}).waitFor();
    if(role!=='admin') {
     const token=await page.evaluate(()=>frappe.csrf_token);
     const response=await context.request.post('https://juan.isambane.co.za/api/method/'+api+'generate_report',{headers:{'X-Frappe-CSRF-Token':token},form:{site:'Bankfontein',from_date:'2098-12-03',to_date:'2098-12-03'}});
     assert.equal(response.status(),403);assert.equal((await response.json()).exc_type,'PermissionError');
     const sites=await page.evaluate(async()=>await $('.ea-module').data('absenteeism').call('site_query',{doctype:'Branch',txt:'',searchfield:'name',start:0,page_len:50}));assert.deepEqual(sites,[['Koppie']]);
    } else {
     // Persist real multi-site, Day/Night and large test submissions through unchanged APIs.
     const specs=[{site:'Koppie',date:'2098-12-03',shift:'Night',count:1},{site:'Bankfontein',date:'2098-12-03',shift:'Day',count:1},{site:'Klipfontein',date:'2098-12-04',shift:'Day',count:23}];
     for(const spec of specs){const name=await page.evaluate(async spec=>{
      const employees=await frappe.db.get_list('Employee',{filters:{branch:spec.site},fields:['name'],limit:Math.max(2,spec.count)});if(employees.length<spec.count)throw Error('Insufficient fixture employees');
      const result=await frappe.call({method:'is_attendance.controllers.absenteeism.save_submission',args:{data:{site:spec.site,date:spec.date,shift:spec.shift,supervisor:employees[0].name,controller:employees[1].name,absent_employees:employees.slice(0,spec.count).map(e=>({employee:e.name,asset_category:'ADT',absence_type:'Leave',remarks:spec.count>1?'Long report remark '.repeat(40):'LAB report-only test'}))}}});return result.message.name;
     },spec);created.push(name);}
     for(const [filters,count]of [[{site:'Koppie',shift:'All'},2],[{shift:'Night'},1],[{site:'Bankfontein',shift:'Day'},1],[{site:'',shift:'All'},3],[{site:'Klipfontein',from_date:'2098-12-04',to_date:'2098-12-04',shift:'Day'},null]]){
      await setFilters(filters);await generate();if(count!==null)assert.equal(await page.locator('.ea-sheet canvas').count(),count);
     }
     const pages=await page.locator('.ea-sheet canvas').count();assert(pages>1,'Large actual report splits into multiple image pages');
     const labels=await page.locator('.ea-sheet canvas').evaluateAll(cs=>cs.map(c=>({height:c.height,label:c.getAttribute('aria-label')})));assert(labels.every(c=>c.height<=2400&&c.label.includes('Total absent: 23')));
     for(let i=0;i<pages;i++){downloading=page.waitForEvent('download');await page.getByRole('button',{name:'Download PNG',exact:true}).nth(i).click();download=await downloading;assert.equal(download.suggestedFilename(),created[2]+`-${i+1}.png`);await download.saveAs(`/tmp/absenteeism-report-only-page-${i+1}.png`);}
     popping=page.waitForEvent('popup');await page.getByRole('button',{name:'Print',exact:true}).first().click();popup=await popping;await popup.waitForFunction(()=>window.__printed===true);assert.equal(await popup.locator('img').count(),pages);await popup.close();
    }
    await setFilters({from_date:'2098-11-01',to_date:'2098-11-01'});await generate();await page.getByText('No absenteeism submissions match these filters.',{exact:true}).waitFor();
    await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
    await page.screenshot({path:'/tmp/absenteeism-report-only-'+role+'.png',fullPage:true});
    assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);assert.deepEqual(serverErrors,[]);
    console.log(`PASS ${role}: report-only default, no capture/tabs, full width, scoped Site autocomplete, date/site/shift filters, PNG, print, empty/mobile, standard-form Open/Report and permissions; zero console/network/5xx errors${role==='admin'?'; real multi-page downloads/print':''}.`);
   } finally {
    for(const name of created)await page.evaluate(async name=>await frappe.call({method:'frappe.client.delete',args:{doctype:'Employee Absence',name}}),name);
    await context.close();
   }
  }
 } finally {await browser.close();}
}
module.exports={runReportBrowser};
if(require.main===module)runReportBrowser().catch(e=>{console.error(e);process.exitCode=1;});
