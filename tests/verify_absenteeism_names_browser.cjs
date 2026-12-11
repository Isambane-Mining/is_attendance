/* LAB standard-form names regression; capture now belongs exclusively to the DocType. */
const {chromium}=require('../../raven/node_modules/playwright');
const fs=require('node:fs');const assert=require('node:assert/strict');
(async()=>{
 const auth=JSON.parse(fs.readFileSync(process.env.ABSENTEEISM_AUTH));let page,savedName;
 const browser=await chromium.launch({headless:true,args:['--no-sandbox','--host-resolver-rules=MAP juan.isambane.co.za 127.0.0.1','--no-proxy-server']});
 try{
  const context=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1600,height:1000}});
  await context.addCookies([{name:'sid',value:auth.sid,domain:'juan.isambane.co.za',path:'/',secure:true,httpOnly:true}]);
  page=await context.newPage();const errors=[],failed=[],serverErrors=[];
  page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
  page.on('requestfailed',r=>failed.push(r.url()));page.on('response',r=>{if(r.status()>=500)serverErrors.push(r.url());});
  await page.goto('https://juan.isambane.co.za/desk/employee-absence',{waitUntil:'domcontentloaded',timeout:60000});
  await page.waitForFunction(()=>!!window.frappe?.boot);
  const employees=await page.evaluate(async()=>{const rows=await frappe.db.get_list('Employee',{filters:{status:'Active'},fields:['name','employee_name'],limit:2000});return rows.sort((a,b)=>b.employee_name.length-a.employee_name.length).slice(0,3);});
  assert.equal(employees.length,3);assert(employees[0].employee_name.length>=25);
  await page.evaluate(()=>{frappe.new_doc('Employee Absence');});
  await page.waitForFunction(()=>window.cur_frm?.doctype==='Employee Absence'&&cur_frm.is_new()&&cur_frm.doc.operator_availability?.length===9);
  await page.evaluate(async()=>await cur_frm.__operator_availability_ready);
  await page.evaluate(async employees=>{
   await cur_frm.set_value({site:'Koppie',date:'2098-12-10',shift:'Day',supervisor:employees[0].name,controller:employees[1].name});
   cur_frm.clear_table('absent_employees');const row=cur_frm.add_child('absent_employees');window.standardRowName=row.name;cur_frm.refresh_field('absent_employees');
   await frappe.model.set_value(row.doctype,row.name,'employee',employees[2].name);await frappe.model.set_value(row.doctype,row.name,'asset_category','ADT');await frappe.model.set_value(row.doctype,row.name,'absence_type','Leave');
  },employees);
  assert.deepEqual(await page.evaluate(()=>({supervisor:cur_frm.doc.supervisor_name,controller:cur_frm.doc.controller_name,employee:cur_frm.doc.absent_employees[0].employee_name})),{supervisor:employees[0].employee_name,controller:employees[1].employee_name,employee:employees[2].employee_name});
  // Delayed first response must never overwrite the latest child selection.
  await page.route('**/api/method/is_attendance.controllers.absenteeism.get_employee_identity',async route=>{
   if(new URLSearchParams(route.request().postData()||'').get('employee')===employees[1].name)await new Promise(resolve=>setTimeout(resolve,800));await route.continue();
  });
  const request=page.waitForRequest(r=>r.url().includes('get_employee_identity')&&(r.postData()||'').includes(encodeURIComponent(employees[1].name)));
  await page.evaluate(e=>{window.firstChange=frappe.model.set_value('Employee Absence Detail',window.standardRowName,'employee',e);},employees[1].name);await request;
  await page.evaluate(async e=>{await frappe.model.set_value('Employee Absence Detail',window.standardRowName,'employee',e);},employees[0].name);
  await page.evaluate(async()=>await window.firstChange);assert.equal(await page.evaluate(()=>cur_frm.doc.absent_employees[0].employee_name),employees[0].employee_name);
  await page.unroute('**/api/method/is_attendance.controllers.absenteeism.get_employee_identity');
  await page.evaluate(async()=>await cur_frm.save());savedName=await page.evaluate(()=>cur_frm.doc.name);assert.match(savedName,/^ABS-2098-12-10-DAY-\d{5,}$/);
  await page.evaluate(async()=>await cur_frm.reload_doc());assert.equal(await page.evaluate(()=>cur_frm.doc.absent_employees[0].employee_name),employees[0].employee_name);
  await page.evaluate(async()=>{await frappe.model.set_value('Employee Absence Detail',cur_frm.doc.absent_employees[0].name,'remarks','Standard form edit regression');await cur_frm.save();});
  assert.equal(await page.evaluate(()=>cur_frm.doc.absent_employees[0].remarks),'Standard form edit regression');
  const history=await page.evaluate(async()=>{const records=await frappe.db.get_list('Employee Absence',{filters:{legacy_absence_record:1},fields:['name'],limit:1});return records.length?await frappe.db.get_doc('Employee Absence',records[0].name):null;});
  if(history){
  await page.evaluate(name=>frappe.set_route('Form','Employee Absence',name),history.name);
  await page.waitForFunction(name=>cur_frm?.doc.name===name,history.name);
  assert.equal(await page.evaluate(()=>cur_frm.doc.date),history.date);
  assert.deepEqual(await page.evaluate(()=>cur_frm.doc.absent_employees.map(r=>r.absence_type)),history.absent_employees.map(r=>r.absence_type));
  await page.getByRole('button',{name:'Report',exact:true}).click();await page.waitForFunction(()=>document.querySelector('.ea-sheet canvas'));
  const historicalLabel=await page.locator('.ea-sheet canvas').first().getAttribute('aria-label');assert(historicalLabel.includes(history.absent_employees[0].absence_type));
  }
  assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);assert.deepEqual(serverErrors,[]);
  console.log('PASS standard form: immediate employee/supervisor/controller names, long names, delayed-selection race, save/reopen/edit, new reference; zero console/network/5xx errors.');
 }finally{
  if(page&&savedName)await page.evaluate(async name=>await frappe.call({method:'frappe.client.delete',args:{doctype:'Employee Absence',name}}),savedName);
  await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
