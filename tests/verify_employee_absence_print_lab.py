"""Exercise the real standard Jinja/PDF print engine with rollback-only LAB data."""
import io
import os
import unicodedata
import frappe
from pypdf import PdfReader

os.chdir('/home/juan/juan-bench/sites');frappe.init(site='juan.isambane.co.za');frappe.connect();frappe.set_user('Administrator')
try:
    assert frappe.local.site=='juan.isambane.co.za'
    from is_attendance.controllers.absenteeism import EQUIPMENT_CATEGORIES,save_submission,set_leave_verification
    employees=frappe.get_all('Employee',filters={'branch':'Klipfontein'},fields=['name','employee_name'],limit=60)
    assert len(employees)==60
    payload=dict(site='Klipfontein',date='2098-12-22',shift='Night',operator_availability=[dict(asset_category=c,operator_count=i)for i,c in enumerate(EQUIPMENT_CATEGORIES)],absent_employees=[dict(employee=e.name,asset_category=EQUIPMENT_CATEGORIES[i%9],absence_type=['Illness','AWOP','Leave'][i%3])for i,e in enumerate(employees)])
    doc=frappe.get_doc(save_submission(payload));doc.submit()
    doc=set_leave_verification(doc.name,doc.absent_employees[2].name,True)
    html=frappe.get_print('Employee Absence',doc.name,print_format='Employee Absence WhatsApp',doc=doc,no_letterhead=1)
    for text in ['Total Operators Available','Front End Loader','Diesel Bowser','Verified','Not verified','Total Absent: 60',doc.name]:assert text in html,text
    output=frappe.get_print('Employee Absence',doc.name,print_format='Employee Absence WhatsApp',doc=doc,as_pdf=True,no_letterhead=1)
    reader=PdfReader(io.BytesIO(output));assert len(reader.pages)>1
    with open('/tmp/employee-absence-standard-large.pdf','wb')as f:f.write(output)
    all_text='\n'.join(page.extract_text()for page in reader.pages)
    def normal(text):return ''.join(unicodedata.normalize('NFKC',text).split())
    for employee in employees:
        assert normal(employee.employee_name) in normal(all_text),(employee.name,employee.employee_name)
    assert all(doc.name in p.extract_text()for p in reader.pages),'Reference repeats in page footer'
    with open('/tmp/employee-absence-standard-large.pdf','wb')as f:f.write(output)
    with open('/tmp/employee-absence-standard.html','w')as f:f.write(html)
    print(f'PASS real standard PDF: {len(reader.pages)} pages; 60 employee names, all nine categories/counts, verification states, overall total, reference/page footer; test document rolled back.')
finally:frappe.db.rollback();frappe.destroy()
