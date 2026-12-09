/* LAB-only capture/name regression using private sessions from the fixture helper. */
const {chromium}=require('../../raven/node_modules/playwright');
const fs=require('fs');const assert=require('node:assert/strict');
(async()=>{
 const auth=JSON.parse(fs.readFileSync(process.env.ABSENTEEISM_AUTH));
 const savedNames=[];let page;
 const browser=await chromium.launch({headless:true,args:['--no-sandbox','--host-resolver-rules=MAP juan.isambane.co.za 127.0.0.1','--no-proxy-server']});
 try {
  const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1600,height:1000}});
  await context.addCookies([{name:'sid',value:auth.sid,domain:'juan.isambane.co.za',path:'/',secure:true,httpOnly:true}]);
  page=await context.newPage();
  const errors=[],failed=[],serverErrors=[];
  page.on("pageerror",e=>errors.push(e.message));page.on("console",m=>{if(m.type()==="error")errors.push(m.text());});
  page.on("requestfailed",r=>failed.push(r.url()));page.on("response",r=>{if(r.status()>=500)serverErrors.push(r.url());});
  await page.goto('https://juan.isambane.co.za/desk/employee-absenteeism-console',{waitUntil:'domcontentloaded',timeout:60000});
  await page.waitForFunction(()=>$('.ea-module').data('absenteeism')?.rows.length);
  await page.evaluate(async()=>{window.ea=$('.ea-module').data('absenteeism');await ea.ready;});
  assert((await page.locator('.ea-employees thead').innerText()).includes('Employee Name'),'Capture table must expose full employee names');
  assert(await page.evaluate(()=>!!ea.controls.supervisor_name && !!ea.controls.controller_name),'Personnel must expose separate name fields');
  const employees=await page.evaluate(async()=>{
   const rows=await frappe.db.get_list('Employee',{filters:{status:'Active'},fields:['name','employee_name'],limit:2000});
   return rows.sort((a,b)=>b.employee_name.length-a.employee_name.length).slice(0,3);
  });assert.equal(employees.length,3);assert(employees[0].employee_name.length>=25,'Use a genuinely long existing Employee name');
  await page.evaluate(async employees=>{
   await ea.controls.site.set_value('Koppie');await ea.controls.date.set_value('2098-12-10');await ea.controls.shift.set_value('Day');
   await ea.controls.supervisor.set_value(employees[0].name);await ea.controls.controller.set_value(employees[1].name);
   await ea.rows[0].controls.employee.set_value(employees[0].name);
  },employees);
  const initial=await page.evaluate(()=>({supervisor:ea.controls.supervisor_name.get_value(),controller:ea.controls.controller_name.get_value(),employee:ea.rows[0].controls.employee_name.get_value(),total:document.querySelector('.ea-total').textContent}));
  assert.equal(initial.employee,employees[0].employee_name);assert.equal(initial.supervisor,employees[0].employee_name);assert.equal(initial.controller,employees[1].employee_name);assert(initial.total.includes('1'));
  assert(await page.getByText(employees[0].employee_name,{exact:true}).first().isVisible(),'Full name is visible before any save');
  assert(await page.evaluate(()=>ea.controls.supervisor_name.df.read_only&&ea.rows[0].controls.employee_name.df.read_only));
  // Hold the first name response while a later employee selection resolves.
  await page.route('**/api/method/is_attendance.controllers.absenteeism.get_employee_identity',async route=>{
   const data=new URLSearchParams(route.request().postData()||'');
   if(data.get('employee')===employees[1].name)await new Promise(resolve=>setTimeout(resolve,800));
   await route.continue();
  });
  const pending=page.waitForRequest(r=>r.url().includes('get_employee_identity')&&(r.postData()||'').includes(encodeURIComponent(employees[1].name)));
  await page.evaluate(a=>{window.firstNameChange=ea.rows[0].controls.employee.set_value(a);},employees[1].name);await pending;
  await page.evaluate(async b=>{await ea.rows[0].controls.employee.set_value(b);},employees[2].name);
  await page.evaluate(async()=>await window.firstNameChange);
  assert.equal(await page.evaluate(()=>ea.rows[0].controls.employee_name.get_value()),employees[2].employee_name,'Late response must not overwrite the new name');
  await page.unroute('**/api/method/is_attendance.controllers.absenteeism.get_employee_identity');
  await page.locator('.ea-add').click();
  await page.evaluate(async e=>{await ea.rows[1].controls.employee.set_value(e.name);await ea.rows[1].controls.absence_type.set_value('Other');await ea.rows[0].controls.absence_type.set_value('Sick Leave');},employees[0]);
  assert.equal(await page.evaluate(()=>ea.rows[1].controls.employee_name.get_value()),employees[0].employee_name);
  // Missing records clear prior names; inactive records retain their real name with a status hint.
  await page.evaluate(async()=>{ea.controls.supervisor.set_input('_MISSING_ABSENTEEISM_EMPLOYEE');await ea.personnelBindings.supervisor.refresh();});
  assert.equal(await page.evaluate(()=>ea.controls.supervisor_name.get_value()||''),'');
  assert(await page.getByText('Employee not found',{exact:true}).isVisible());
  const inactive=await page.evaluate(async()=>await frappe.db.get_list('Employee',{filters:{status:'Inactive'},fields:['name','employee_name'],limit:1}));
  if(inactive.length){await page.evaluate(async e=>{await ea.controls.supervisor.set_value(e.name);},inactive[0]);assert.equal(await page.evaluate(()=>ea.controls.supervisor_name.get_value()),inactive[0].employee_name);assert(await page.getByText('Employee status: Inactive',{exact:true}).isVisible());}
  await page.evaluate(async e=>{await ea.controls.supervisor.set_value(e.name);},employees[0]);
  await page.screenshot({path:'/tmp/absenteeism-names-capture.png',fullPage:true});
  await page.locator('.ea-save').click();await page.waitForFunction(()=>ea.doc?.name&&!ea.dirty);const dayName=await page.evaluate(()=>ea.doc.name);savedNames.push(dayName);
  assert.match(dayName,/^ABS-2098-12-10-DAY-\d{5,}$/);
  const saved=await page.evaluate(()=>ea.doc);assert.equal(saved.absent_employees[0].employee_name,employees[2].employee_name);assert.equal(saved.supervisor_name,employees[0].employee_name);
  await page.evaluate(async name=>{await ea.reset();ea.open(name);},dayName);await page.waitForFunction(name=>ea.doc?.name===name&&!ea.loading,dayName);
  assert.equal(await page.evaluate(()=>ea.rows[0].controls.employee_name.get_value()),employees[2].employee_name);
  // Save a separate Night submission through the same actual Capture page.
  await page.evaluate(async employees=>{await ea.reset();for(const [field,value]of Object.entries({site:'Koppie',date:'2098-12-10',shift:'Night',supervisor:employees[0].name,controller:employees[1].name}))await ea.controls[field].set_value(value);await ea.rows[0].controls.employee.set_value(employees[0].name);await ea.rows[0].controls.absence_type.set_value('Other');},employees);
  await page.locator('.ea-save').click();await page.waitForFunction(()=>ea.doc?.shift==='Night'&&!ea.dirty);const nightName=await page.evaluate(()=>ea.doc.name);savedNames.push(nightName);assert.match(nightName,/^ABS-2098-12-10-NIGHT-\d{5,}$/);
  // Opening another document or New must invalidate an older pending load.
  await page.route('**/api/method/is_attendance.controllers.absenteeism.load_submission',async route=>{
   if(new URLSearchParams(route.request().postData()||'').get('name')===dayName)await new Promise(resolve=>setTimeout(resolve,900));
   await route.continue();
  });
  let loadingRequest=page.waitForRequest(r=>r.url().includes('load_submission')&&(r.postData()||'').includes(encodeURIComponent(dayName)));
  await page.evaluate(name=>{ea.open(name);},dayName);await loadingRequest;
  const lockedDuringLoad=await page.evaluate(()=>document.querySelector('.ea-add').disabled);
  await page.evaluate(name=>{ea.open(name);},nightName);await page.waitForTimeout(1200);
  assert.equal(await page.evaluate(()=>ea.doc.name),nightName,'Late load must not replace a newer document');assert(lockedDuringLoad,'Capture editing locks during document loading');
  loadingRequest=page.waitForRequest(r=>r.url().includes('load_submission')&&(r.postData()||'').includes(encodeURIComponent(dayName)));
  await page.evaluate(name=>{ea.open(name);},dayName);await loadingRequest;await page.evaluate(async()=>await ea.reset());await page.waitForTimeout(1200);
  assert.equal(await page.evaluate(()=>ea.doc),null,'New must invalidate a pending document load');
  await page.unroute('**/api/method/is_attendance.controllers.absenteeism.load_submission');
  // Existing legacy references remain selectable with site/date/shift metadata.
  const selector=page.locator('.ea-existing input');await selector.fill(auth.fixture_name);
  const legacyOption=page.locator('[role="option"]').filter({hasText:auth.fixture_name});await legacyOption.first().waitFor();
  const description=await legacyOption.first().innerText();assert(description.includes('Koppie')&&description.includes('2098-12-03')&&description.includes('Day'));await legacyOption.first().click();await page.locator('.ea-load').click();
  await page.waitForFunction(name=>ea.doc?.name===name&&!ea.loading,auth.fixture_name);assert.equal(await page.evaluate(()=>ea.doc.name),auth.fixture_name);
  assert(await page.evaluate(()=>!!ea.controls.supervisor_name.get_value()&&!!ea.controls.controller_name.get_value()&&!!ea.rows[0].controls.employee_name.get_value()));
  // The same report renderer receives names and references for legacy and new records.
  for(const date of ['2098-12-03','2098-12-10']) {
   await page.locator('[data-tab="report"]').click();
   await page.evaluate(async date=>{for(const [key,value] of Object.entries({site:'Koppie',from_date:date,to_date:date,shift:'All'}))await ea.filters[key].set_value(value);},date);
   await page.locator('.ea-generate').click();await page.locator('.ea-sheet canvas').first().waitFor();
   const labels=await page.locator('.ea-sheet canvas').evaluateAll(cs=>cs.map(c=>c.getAttribute('aria-label')));assert(labels.every(l=>l.includes('Total absent:')));
   const exportData=await page.evaluate(async date=>await ea.call('generate_report',{from_date:date,to_date:date,site:'Koppie',shift:'All'}),date);
   assert(exportData.reports.every(r=>r.supervisor_name&&r.controller_name&&r.absent_employees.every(e=>e.employee_name)));
   assert(exportData.reports.some(r=>date==='2098-12-03'?r.name===auth.fixture_name:r.name===dayName));
   const downloaded=page.waitForEvent('download');await page.getByText('Download PNG',{exact:true}).first().click();const file=await downloaded;await file.saveAs('/tmp/absenteeism-names-'+date+'.png');
  }
  // Standard DocType form uses the same client helper and scoped API, before saving.
  await page.evaluate(()=>{frappe.new_doc('Employee Absenteeism');});
  await page.waitForFunction(()=>window.cur_frm?.doctype==='Employee Absenteeism'&&cur_frm.is_new());
  await page.evaluate(async employees=>{
   await cur_frm.set_value('supervisor',employees[0].name);await cur_frm.set_value('controller',employees[1].name);
   const row=cur_frm.add_child('absent_employees');window.standardRowName=row.name;cur_frm.refresh_field('absent_employees');
   await frappe.model.set_value(row.doctype,row.name,'employee',employees[2].name);
  },employees);
  const standard=await page.evaluate(()=>({supervisor:cur_frm.doc.supervisor_name,controller:cur_frm.doc.controller_name,employee:cur_frm.doc.absent_employees.find(r=>r.name===window.standardRowName).employee_name}));
  assert.deepEqual(standard,{supervisor:employees[0].employee_name,controller:employees[1].employee_name,employee:employees[2].employee_name});
  assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);assert.deepEqual(serverErrors,[]);
  console.log('PASS LAB names: immediate full names and long-name visibility; rapid selection race; missing/inactive records; totals; save/reopen; Day/Night names; legacy selector/report PNGs; standard-form parent/child lookup; zero console/network/HTTP 5xx errors.');
 }finally{
  if(page)for(const name of savedNames)await page.evaluate(async name=>await frappe.call({method:'frappe.client.delete',args:{doctype:'Employee Absenteeism',name}}),name);
  await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
