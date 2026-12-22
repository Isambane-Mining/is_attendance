const {chromium}=require('../../raven/node_modules/playwright');
const assert=require('node:assert/strict');const path=require('node:path');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 try {
  const page=await browser.newPage();
  await page.evaluate(()=>{window.is_attendance={};window.frappe={provide:()=>{}};const draw=CanvasRenderingContext2D.prototype.fillText;CanvasRenderingContext2D.prototype.fillText=function(text,...args){(this.canvas.__texts||=[]).push(String(text));return draw.call(this,text,...args);};});
  await page.addScriptTag({path:path.resolve(__dirname,'../is_attendance/public/js/employee_absenteeism_report.js')});
  for(const remarks of ['Medical certificate pending','word '.repeat(200),'\n'.repeat(999)]) {
   const result=await page.evaluate(async remarks=>{
    const report={name:'ABS-2098-12-10-DAY-00001',site:'Koppie',date:'2026-12-08',shift:'Day',supervisor_name:'Supervisor',controller_name:'Controller',captured_by:'Test User',total_absent:23,absent_employees:Array.from({length:23},(_,i)=>({employee:'E'+i,employee_name:'Employee '+i,absence_type:'Family Responsibility Leave',remarks}))};
    const canvases=is_attendance.render_absenteeism(report,'2026-12-08 12:00');
    const images=[];
    for(const c of canvases)images.push({width:c.width,height:c.height,ok:!!await new Promise(r=>c.toBlob(r)),label:c.getAttribute('aria-label'),footer:c.__texts.find(t=>t.startsWith(report.name)),count:c.__texts.find(t=>t.startsWith('TOTAL ABSENT:'))});
    return images;
   },remarks);
   assert(result.length>0);assert(result.every(r=>r.width===1800&&r.height<=2400&&r.ok),'Each PNG must have bounded dimensions and render to a nonempty blob');
   assert(result.map(r=>r.label).join(';').includes('Employee 22:'));
   result.forEach((image,index)=>{assert.equal(image.count,'TOTAL ABSENT: 23');assert.equal(image.footer,`ABS-2098-12-10-DAY-00001 · Page ${index+1}/${result.length}`);});
  }
  const operational=await page.evaluate(()=>{
   const report={name:'ABS-2098-12-18-DAY-00001',site:'Koppie',date:'2098-12-18',shift:'Day',submitted_on:'2098-12-18 06:00:00',captured_by:'Control Clerk',total_absent:60,operator_availability:['ADT','Excavator','Dozer','Grader','Service Truck','Diesel Bowser','Water Bowser','TLB','Front End Loader'].map((asset_category,i)=>({asset_category,operator_count:i})),absent_employees:Array.from({length:60},(_,i)=>({employee_name:'Full Employee Name '+i,asset_category:'ADT',absence_type:['Illness','AWOP','Leave'][i%3],leave_application_verified:i===2}))};
   return is_attendance.render_absenteeism(report,'2098-12-18 06:01').map(c=>({height:c.height,footer:c.__texts.find(t=>t.startsWith(report.name)),texts:c.__texts,label:c.getAttribute('aria-label')}));
  });
  assert(operational.length>1);operational.forEach((c,i)=>{assert(c.height<=2400);assert.equal(c.footer,`ABS-2098-12-18-DAY-00001 · Page ${i+1}/${operational.length}`);for(const text of ['TOTAL ABSENT: 60','TOTAL OPERATORS AVAILABLE: 36','Water Bowser','Front End Loader','Submitted: 2098-12-18 06:00:00'])assert(c.texts.includes(text));assert(c.label.includes('ADT: 0'));});
  assert(operational.some(c=>c.texts.includes('Verified'))&&operational.some(c=>c.texts.includes('Not verified')));
  const multi = await page.evaluate(() => {
   const report = {
    name: 'ABS-2098-12-18-DAY-00002', site: 'Koppie', date: '2098-12-18', shift: 'Day',
    captured_by: 'Test', total_absent: 0, absent_employees: [],
    operator_availability: [{asset_category:'Excavator',operator_count:42}],
    total_operators_available: 44, multi_skilled_available: 42, multi_skilled_unallocated: 2,
    multi_skilled_allocations: Array.from({length:40}, (_, i) => ({employee_name:'Multi Operator ' + i, allocated_to:'Excavator'})),
   };
   return is_attendance.render_absenteeism(report, '2098-12-18 06:01')
       .map(c => ({height:c.height, texts:c.__texts, label:c.getAttribute('aria-label')}));
  });
  assert(multi.length > 1);
  assert(multi.every(c => c.height <= 2400 && c.texts.includes('TOTAL OPERATORS AVAILABLE: 44')));
  assert(multi[0].texts.includes('MULTI-SKILLED: 42 AVAILABLE · 40 ALLOCATED · 2 UNALLOCATED'));
  assert(multi.some(c => c.texts.includes('ALLOCATED TO') && c.texts.includes('Multi Operator 39')));
  assert(multi.some(c => c.label.includes('Multi Operator 39: allocated to Excavator')));
  console.log('PASS renderer: ordinary, 1000-character and newline-heavy remarks; height-based pagination; all rows represented; PNG blobs render within 1800×2400.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
