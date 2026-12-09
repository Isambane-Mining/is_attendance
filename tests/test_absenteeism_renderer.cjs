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
  console.log('PASS renderer: ordinary, 1000-character and newline-heavy remarks; height-based pagination; all rows represented; PNG blobs render within 1800×2400.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
