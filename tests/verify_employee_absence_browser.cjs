/* Actual LAB Control Clerk create/save/submit workflow; temporary records deleted by admin. */
const {chromium}=require('../../raven/node_modules/playwright');const fs=require('node:fs');const assert=require('node:assert/strict');
(async()=>{
 const auth=JSON.parse(fs.readFileSync(process.env.ABSENTEEISM_AUTH));const saved=[];
 const browser=await chromium.launch({headless:true,args:['--no-sandbox','--host-resolver-rules=MAP juan.isambane.co.za 127.0.0.1','--no-proxy-server']});
 try{
  const ctx=await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:1500,height:1100}});
  await ctx.addCookies([{name:'sid',value:auth.control_sid,domain:'juan.isambane.co.za',path:'/',secure:true,httpOnly:true}]);
  const page=await ctx.newPage();const errors=[],failed=[],serverErrors=[];
  page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});page.on('requestfailed',r=>failed.push(r.url()));page.on('response',r=>{if(r.status()>=500)serverErrors.push(r.url());});
  await page.goto('https://juan.isambane.co.za/desk/employee-absence',{waitUntil:'domcontentloaded',timeout:60000});await page.waitForFunction(()=>frappe.boot);
  for(const shift of ['Day','Night']){
   await page.evaluate(()=>frappe.new_doc('Employee Absence'));
   await page.waitForFunction(()=>window.cur_frm?.doctype==='Employee Absence'&&cur_frm.is_new()&&!!cur_frm.__absenteeism_identity_ready);
   assert.equal(await page.evaluate(()=>cur_frm.doc.date),await page.evaluate(()=>frappe.datetime.get_today()),'New date defaults to today');
   await page.evaluate(async()=>await cur_frm.__operator_availability_ready);
   const seeded=await page.evaluate(()=>cur_frm.doc.operator_availability.map(r=>({category:r.asset_category,count:r.operator_count})));
   assert.deepEqual(seeded.map(r=>r.category),['ADT','Excavator','Dozer','Grader','Service Truck','Diesel Bowsers','Water Bowser','TLB','FEL']);
   assert(seeded.every(r=>r.count===0),'All new counts start at zero');
   assert(await page.evaluate(()=>cur_frm.fields_dict.operator_availability.grid.get_docfield('asset_category').read_only));
   assert(!await page.evaluate(()=>cur_frm.fields_dict.operator_availability.grid.get_docfield('operator_count').read_only));
   assert.equal(await page.locator('[data-fieldname="operator_availability"] .grid-add-row:visible').count(),0);
   assert.equal(await page.locator('[data-fieldname="operator_availability"] .grid-remove-rows:visible').count(),0);
   const firstRow=page.locator('[data-fieldname="operator_availability"] .grid-row[data-idx="1"]');
   const countInput=firstRow.locator('input[data-fieldname="operator_count"]:visible');
   if(!await countInput.count())await firstRow.locator('[data-fieldname="operator_count"]:visible').first().click();
   assert(await countInput.isEditable());
   for(const input of await firstRow.locator('input[data-fieldname="asset_category"]:visible').all())assert(!await input.isEditable(),'Asset Category inputs must be locked');
   await countInput.fill('4');await countInput.press('Tab');
   const initialIds=await page.evaluate(()=>cur_frm.doc.operator_availability.map(r=>r.name));
   await page.evaluate(async()=>{await cur_frm.trigger('onload');await cur_frm.refresh();});
   assert.equal(await page.evaluate(()=>cur_frm.doc.operator_availability[0].operator_count),4,'A new-form refresh must not reset entered counts');
   assert.deepEqual(await page.evaluate(()=>cur_frm.doc.operator_availability.map(r=>r.name)),initialIds,'Repeated onload/refresh must not duplicate rows');


   const state=await page.evaluate(()=>({label:cur_frm.fields_dict.site.df.label,verified:frappe.meta.get_docfield('Employee Absence Detail','leave_application_verified',cur_frm.doc.name),types:frappe.meta.get_docfield('Employee Absence Detail','absence_type',cur_frm.doc.name).options}));
   assert.equal(state.label,'Branch');assert(state.verified.read_only&&state.verified.allow_on_submit);assert.equal(state.types,'\nIllness\nAWOP\nLeave');
   // Actual category Link autocomplete uses existing mining masters.
   const categories=await page.evaluate(async()=>{const r=await frappe.call({method:'is_attendance.controllers.absenteeism.category_query',args:{doctype:'Asset Category',txt:'',searchfield:'name',start:0,page_len:20}});return r.message;});assert.equal(categories.length,9);assert(categories.some(r=>r[0]==='FEL'&&r[1]==='Front End Loader'));
   const employees=await page.evaluate(async()=>{const r=await frappe.call({method:'is_attendance.controllers.absenteeism.employee_query',args:{doctype:'Employee',txt:'',searchfield:'name',start:0,page_len:3}});return r.message;});assert.equal(employees.length,3);
   await page.evaluate(async({shift,categories,employees})=>{
    await cur_frm.set_value({site:'Koppie',date:'2098-12-18',shift,supervisor:employees[0][0],controller:employees[1][0]});
    for(const [i,row]of cur_frm.doc.operator_availability.entries())await frappe.model.set_value(row.doctype,row.name,'operator_count',[4,2,1,0,3,1,0,0,2][i]);
    await cur_frm.refresh();
    cur_frm.clear_table('absent_employees');
    for(const [i,e]of employees.entries()){const row=cur_frm.add_child('absent_employees',{asset_category:categories[i][0],absence_type:['Illness','AWOP','Leave'][i]});await frappe.model.set_value(row.doctype,row.name,'employee',e[0]);}
    cur_frm.refresh_field('absent_employees');
   },{shift,categories,employees});
   assert.deepEqual(await page.evaluate(()=>cur_frm.doc.absent_employees.map(r=>r.employee_name)),employees.map(e=>e[1]));
   await page.locator('.page-container:visible .primary-action').click();
   await page.waitForFunction(()=>!cur_frm.is_new()&&!cur_frm.is_dirty());const name=await page.evaluate(()=>cur_frm.doc.name);saved.push(name);assert.match(name,new RegExp(`^ABS-2098-12-18-${shift.toUpperCase()}-\\d{5,}$`));
   const before=await page.evaluate(()=>cur_frm.doc.operator_availability.map(r=>({name:r.name,category:r.asset_category,count:r.operator_count})));
   await page.reload({waitUntil:'domcontentloaded'});await page.waitForFunction(name=>window.cur_frm?.doc.name===name,name);
   await page.evaluate(()=>cur_frm.refresh());
   assert.deepEqual(await page.evaluate(()=>cur_frm.doc.operator_availability.map(r=>({name:r.name,category:r.asset_category,count:r.operator_count}))),before,'Reopen/refresh preserves rows and captured counts');
   await page.evaluate(async()=>{const r=cur_frm.doc.operator_availability[0];await frappe.model.set_value(r.doctype,r.name,'operator_count',5);await cur_frm.save();});
   await page.reload({waitUntil:'domcontentloaded'});await page.waitForFunction(name=>window.cur_frm?.doc.name===name,name);
   assert.equal(await page.evaluate(()=>cur_frm.doc.operator_availability.length),9);
   assert.equal(await page.evaluate(()=>cur_frm.doc.operator_availability[0].operator_count),5);
   await page.getByRole('button',{name:'Submit',exact:true}).click();
   await page.locator('.modal:visible').getByRole('button',{name:'Yes',exact:true}).click();
   await page.waitForFunction(()=>cur_frm.doc.docstatus===1&&!cur_frm.is_dirty());
   const attack=await page.evaluate(()=>({csrf:frappe.csrf_token,child:{...cur_frm.doc.absent_employees[2],leave_application_verified:1},availability:{...cur_frm.doc.operator_availability[0],operator_count:999}}));
   for(const child of [attack.child,attack.availability]){
    const blocked=await ctx.request.post('https://juan.isambane.co.za/api/method/frappe.client.save',{headers:{'X-Frappe-CSRF-Token':attack.csrf},form:{doc:JSON.stringify(child)}});
    assert.equal(blocked.status(),403,'Generic direct child saves must not bypass parent/security checks');assert.equal((await blocked.json()).exc_type,'PermissionError');
   }
   assert(await page.evaluate(()=>!!cur_frm.doc.submitted_on));assert(await page.evaluate(()=>cur_frm.doc.absent_employees.every(r=>!r.leave_application_verified)),'Leave never verifies automatically');
   assert.equal(await page.evaluate(()=>cur_frm.fields_dict.site.get_status()),'Read');
   assert.equal(await page.evaluate(()=>cur_frm.fields_dict.operator_availability.get_status()),'Read');
   assert.equal(await page.getByRole('button',{name:'Save',exact:true}).count(),0);
   await page.evaluate(async()=>await cur_frm.reload_doc());assert.equal(await page.evaluate(()=>cur_frm.doc.date),'2098-12-18','Existing date must not be overwritten');
   await page.screenshot({path:`/tmp/employee-absence-${shift.toLowerCase()}-submitted.png`,fullPage:true});
   await page.getByRole('button',{name:'Report',exact:true}).click();await page.waitForFunction(()=>document.querySelector('.ea-sheet canvas'));
   const label=await page.locator('.ea-sheet canvas').first().getAttribute('aria-label');assert(label.includes('ADT: 5')&&label.includes('Total absent: 3')&&label.includes('Not verified'));
   assert.equal(await page.locator('.ea-capture,.ea-tabs').count(),0);
   const printed=await ctx.request.get('https://juan.isambane.co.za/printview',{params:{doctype:'Employee Absence',name,format:'Employee Absence WhatsApp',no_letterhead:'1'}});assert.equal(printed.status(),200);const html=await printed.text();
   const labels=['ADT','Excavator','Dozer','Grader','Service Truck','Diesel Bowser','Water Bowser','TLB','Front End Loader'];let position=html.indexOf('Operator Availability');for(const label of labels){const next=html.indexOf(label,position+1);assert(next>position,'Printed categories preserve the required order');position=next;}assert(html.includes('class="number">0</td>'),'Printed zero counts remain visible');
  }
  assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);assert.deepEqual(serverErrors,[]);
  console.log('PASS Control Clerk actual form: today default, nine existing categories/manual counts including zero, three scoped employee identities/types, Day/Night save and Submit confirmation, immutable submitted form, verification stays false, date preserved, report-only console with availability; zero console/network/5xx errors.');
 }finally{
  // Cleanup is server-side and restricted to the exact synthetic references created above.
  fs.writeFileSync('/tmp/employee-absence-browser-records.json',JSON.stringify(saved),{mode:0o600});
  await browser.close();
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
