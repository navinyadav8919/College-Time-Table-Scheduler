/* app.js
   Frontend logic for the College Timetable Scheduler.
   Updated compatibility layer so HTML IDs used in your provided index.html
   map to the functions and selectors used in the original script.
   Core scheduling logic is unchanged.
*/

const appState = {
  currentTab: 'dashboard',
  currentDataSection: 'departments',
  departments: {},   // {code: {name, sections, years}}
  faculty: [],       // list of faculty objects
  subjects: [],      // list of subjects
  rooms: [],         // list of rooms {number,type,capacity}
  sections: [],      // list of sections {name,department,year,students}
  schedule: {},      // schedule[sectionName] = {Day: {PeriodId: slotObj}}
  teachingAssignments: {}, // loaded from data/teaching_assignments.json
  timeStructure: {
    periods: [
      {id: 'P1', name: 'Period 1', start_time: '09:00', end_time: '10:15', duration: 75},
      {id: 'P2', name: 'Period 2', start_time: '10:15', end_time: '11:15', duration: 60},
      {id: 'P3', name: 'Period 3', start_time: '11:15', end_time: '12:15', duration: 60},
      {id: 'LUNCH', name: 'Lunch Break', start_time: '12:15', end_time: '13:00', duration: 45},
      {id: 'P4', name: 'Period 4', start_time: '13:00', end_time: '14:00', duration: 60},
      {id: 'P5', name: 'Period 5', start_time: '14:00', end_time: '15:00', duration: 60},
      {id: 'P6', name: 'Period 6', start_time: '15:00', end_time: '16:00', duration: 60}
    ],
    days: ['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'],
    workingPeriods: ['P1','P2','P3','P4','P5','P6']
  }
};

/* ------------------------------
   Init
   ------------------------------ */
document.addEventListener('DOMContentLoaded', function() {
  initializeApp();
});

function initializeApp(){
  loadInitialData();
  setupEventListeners();
  initializeDashboard();
  initializeGenerationSelectors();
  loadTeachingAssignments();
  updateStatistics();
  // Compatibility: ensure generate button is active
  setGenerateButtonEnabled(true);
}

/* ------------------------------
   Event listeners
   ------------------------------ */
function setupEventListeners(){
  document.querySelectorAll('.nav-tab').forEach(tab=>{
    tab.addEventListener('click', e=>{
      const t = e.currentTarget.getAttribute('data-tab');
      switchTab(t);
    });
  });
  document.querySelectorAll('.data-tab').forEach(tab=>{
    tab.addEventListener('click', e=>{
      const s = e.currentTarget.getAttribute('data-section');
      switchDataSection(s);
    });
  });

  // Bind known / possible generate button IDs (compatibility)
  const btnNames = ['btn-generate','generate-btn','btn-generate-main'];
  let bound = false;
  btnNames.forEach(id=>{
    const el = document.getElementById(id);
    if(el){
      el.addEventListener('click', generateSchedule);
      bound = true;
    }
  });
  // If not found, add document-level listener for clicks on element with class btn--primary + contains 'Generate'
  if(!bound){
    document.addEventListener('click', (e)=>{
      const t = e.target;
      if(t && (t.id === 'generate-btn' || t.textContent?.trim().toLowerCase().includes('generate schedule')) ){
        generateSchedule();
      }
    });
  }

  // Also keep backward-compatible listeners used earlier in the script
  document.getElementById('btn-generate')?.addEventListener('click', async ()=>{
    const mode = document.querySelector('input[name="gen-mode"]:checked')?.value || 'client';
    if(mode==='client') generateScheduleClient(); else await callBackendGenerate();
  });

  // Export buttons: bind if present
  const exX = document.getElementById('btn-export-xlsx');
  const exP = document.getElementById('btn-export-pdf');
  exX?.addEventListener('click', exportToExcel);
  exP?.addEventListener('click', exportToPDF);

  // If there are inline onclicks in HTML (export buttons), they will still call exportToExcel/exportToPDF directly.

  // Make nav-tab keyboard accessible (enter)
  document.querySelectorAll('.nav-tab').forEach(tab=>{
    tab.addEventListener('keydown', e=>{
      if(e.key === 'Enter' || e.key === ' ') { tab.click(); e.preventDefault(); }
    });
  });
}

/* ------------------------------
   Initial data (keeps previous defaults)
   ------------------------------ */
function loadInitialData(){
  appState.departments = {
    'CSE': {name:'Computer Science Engineering', sections:['CSE-A','CSE-B','CSE-C','CSE-D'], years:[2,3,4]},
    'AIML': {name:'Artificial Intelligence & Machine Learning', sections:['AIML-A','AIML-B','AIML-C'], years:[2,3,4]},
    'DS': {name:'Data Science', sections:['DS-A','DS-B','DS-C'], years:[2,3,4]},
    'EEE': {name:'Electrical & Electronics Engineering', sections:['EEE-A'], years:[2,3,4]},
    'MECH': {name:'Mechanical Engineering', sections:['MECH-A'], years:[2,3,4]},
    'ECE': {name:'Electronics & Communication Engineering', sections:['ECE-A'], years:[2,3,4]},
    'CS': {name:'Cyber Security', sections:['CS-A'], years:[4]},
    'IOT': {name:'Internet of Things', sections:['IOT-A'], years:[4]}
  };

  const regularRooms = ['F01','F02','F03','F04','F05','F06','F08','F11','F12','S01','S02','S03','S04','S05','S06','S08','S09','S11','S13','S14','G01','G02','G05','G06','G07','G08','G11','G12','G13','G14'];
  const labRooms = ['Computer Lab 1','Computer Lab 2','Electronics Lab','Mechanical Lab','EEE Lab','Physics Lab','Chemistry Lab'];
  const specialRooms = ['Library','Sports Complex','Auditorium','Seminar Hall'];
  appState.rooms = [
    ...regularRooms.map(r=>({number:r,type:'REGULAR',capacity:60})),
    ...labRooms.map(r=>({number:r,type:'LAB',capacity:30})),
    ...specialRooms.map(r=>({number:r,type:'SPECIAL',capacity:100}))
  ];

  appState.subjects = [
    {code:'CV&R', name:'Computer Vision & Robotics', type:'THEORY', hours_per_week:4},
    {code:'FullStack', name:'Full Stack Web Development', type:'THEORY', hours_per_week:4},
    {code:'NP', name:'Network Programming', type:'THEORY', hours_per_week:3},
    {code:'BCT', name:'BlockChain Technology', type:'THEORY', hours_per_week:3},
    {code:'RTOS', name:'Real Time Operating Systems', type:'THEORY', hours_per_week:3}
  ];

  appState.sections = [];
  Object.keys(appState.departments).forEach(dept=>{
    const d = appState.departments[dept];
    d.sections.forEach(sec=>{
      d.years.forEach(y=>{
        appState.sections.push({name:sec, department:dept, year:y, students:60});
      });
    });
  });

  updateDepartmentsList();
  updateSubjectsList();
  updateRoomsList();
  updateSectionsList();
  updateDropdowns();
}

/* ------------------------------
   UI switching & list updates
   ------------------------------ */
function switchTab(tabName){
  if(!tabName) return;
  document.querySelectorAll('.nav-tab').forEach(t=>t.classList.remove('active'));
  const active = document.querySelector(`[data-tab="${tabName}"]`);
  if(active) active.classList.add('active');
  document.querySelectorAll('.tab-content').forEach(c=>c.classList.remove('active'));
  const content = document.getElementById(tabName);
  if(content) content.classList.add('active');
  appState.currentTab = tabName;
  if(tabName === 'dashboard') initializeDashboard();
  if(tabName === 'results') displayTimetable();
}

function switchDataSection(sectionName){
  if(!sectionName) return;
  document.querySelectorAll('.data-tab').forEach(t=>t.classList.remove('active'));
  const active = document.querySelector(`[data-section="${sectionName}"]`);
  if(active) active.classList.add('active');
  document.querySelectorAll('.data-section').forEach(s=>s.classList.remove('active'));
  const content = document.getElementById(`${sectionName}-section`);
  if(content) content.classList.add('active');
  appState.currentDataSection = sectionName;
}

function updateDepartmentsList(){
  const list = document.getElementById('departments-list'); if(!list) return; list.innerHTML='';
  Object.keys(appState.departments).forEach(code=>{
    const dept = appState.departments[code];
    const item = document.createElement('div'); item.className='data-item';
    item.innerHTML = `
      <div>
        <div class="data-item-title">${code} - ${dept.name}</div>
        <div class="data-item-meta">Sections: ${dept.sections.length} | Years: ${dept.years.join(', ')}</div>
      </div>
      <div class="data-item-actions">
        <button class="btn btn--outline" type="button" onclick="editDepartment('${code}')">Edit</button>
        <button class="btn btn--outline" type="button" onclick="deleteDepartment('${code}')">Delete</button>
      </div>
    `;
    list.appendChild(item);
  });
  const facDept = document.getElementById('faculty-dept'); const sectionDept = document.getElementById('section-dept');
  [facDept, sectionDept].forEach(sel=>{
    if(!sel) return;
    const cur = sel.value;
    sel.innerHTML = '<option value="">Select Department</option>';
    Object.keys(appState.departments).forEach(code=>{
      const opt = document.createElement('option'); opt.value = code; opt.textContent = code; sel.appendChild(opt);
    });
    sel.value = cur;
  });
}

function updateSubjectsList(){
  const list = document.getElementById('subjects-list'); if(!list) return; list.innerHTML='';
  appState.subjects.forEach((s, idx)=>{
    const item = document.createElement('div'); item.className='data-item';
    item.innerHTML = `
      <div>
        <div class="data-item-title">${s.code} - ${s.name}</div>
        <div class="data-item-meta">Type: ${s.type} | Hours: ${s.hoursPerWeek || s.hours_per_week || s.hours_perWeek || 0}/week</div>
      </div>
      <div class="data-item-actions">
        <button class="btn btn--outline" type="button" onclick="editSubject(${idx})">Edit</button>
        <button class="btn btn--outline" type="button" onclick="deleteSubject(${idx})">Delete</button>
      </div>
    `;
    list.appendChild(item);
  });
}

function updateRoomsList(){
  const list = document.getElementById('rooms-list'); if(!list) return; list.innerHTML='';
  appState.rooms.forEach((r, idx)=>{
    const item = document.createElement('div'); item.className='data-item';
    item.innerHTML = `
      <div>
        <div class="data-item-title">${r.number}</div>
        <div class="data-item-meta">Type: ${r.type} | Capacity: ${r.capacity || ''}</div>
      </div>
      <div class="data-item-actions">
        <button class="btn btn--outline" type="button" onclick="editRoom(${idx})">Edit</button>
        <button class="btn btn--outline" type="button" onclick="deleteRoom(${idx})">Delete</button>
      </div>
    `;
    list.appendChild(item);
  });
}

function updateSectionsList(){
  const list = document.getElementById('sections-list'); if(!list) return; list.innerHTML='';
  appState.sections.forEach((s, idx)=>{
    const item = document.createElement('div'); item.className='data-item';
    item.innerHTML = `
      <div>
        <div class="data-item-title">${s.name} (${s.department})</div>
        <div class="data-item-meta">Year: ${s.year} | Students: ${s.students}</div>
      </div>
      <div class="data-item-actions">
        <button class="btn btn--outline" type="button" onclick="editSection(${idx})">Edit</button>
        <button class="btn btn--outline" type="button" onclick="deleteSection(${idx})">Delete</button>
      </div>
    `;
    list.appendChild(item);
  });
}

function updateDropdowns(){
  const genBranch = document.getElementById('gen-branch'); const genSection = document.getElementById('gen-section');
  if(genBranch && genSection){
    genBranch.innerHTML = '';
    Object.keys(appState.departments).forEach(code=>{
      const opt = document.createElement('option'); opt.value = code; opt.textContent = code; genBranch.appendChild(opt);
    });
    initializeGenerationSelectors();
  }
}

/* ------------------------------
  CRUD operations
  ------------------------------ */
function addDepartment(){
  const code = (document.getElementById('dept-code').value || '').trim().toUpperCase();
  const name = (document.getElementById('dept-name').value || '').trim();
  if(!code || !name){ showAlert('Please fill in department code and name','error'); return; }
  if(appState.departments[code]){ showAlert('Department code exists','error'); return; }
  appState.departments[code] = {name, sections:[], years:[2,3,4]};
  updateDepartmentsList(); updateDropdowns(); updateStatistics();
  document.getElementById('dept-code').value=''; document.getElementById('dept-name').value='';
  showAlert('Department added','success');
}

function deleteDepartment(code){
  if(!confirm(`Delete department ${code}?`)) return;
  delete appState.departments[code];
  updateDepartmentsList(); updateDropdowns(); updateStatistics();
  showAlert('Department deleted','success');
}
function editDepartment(code){ showAlert('Edit department: future enhancement','info'); }

function addFaculty(){
  const name = (document.getElementById('faculty-name').value || '').trim();
  const dept = (document.getElementById('faculty-dept').value || '').trim();
  const hours = parseInt(document.getElementById('faculty-hours').value || '20',10);
  if(!name || !dept){ showAlert('Please fill faculty name and department','error'); return; }
  const f = { id: Date.now(), name, department:dept, max_hours_per_week: hours, subjects: [], availability: {} };
  appState.faculty.push(f);
  updateFacultyList(); updateStatistics();
  document.getElementById('faculty-name').value=''; document.getElementById('faculty-dept').value='';
  showAlert('Faculty added','success');
}
function updateFacultyList(){ const list=document.getElementById('faculty-list'); if(!list) return; list.innerHTML=''; appState.faculty.forEach(f=>{ const item=document.createElement('div'); item.className='data-item'; item.innerHTML=`<div><div class="data-item-title">${f.name}</div><div class="data-item-meta">Dept: ${f.department} | Max Hours: ${f.max_hours_per_week}/week</div></div><div class="data-item-actions"><button class="btn btn--outline" type="button" onclick="editFaculty(${f.id})">Edit</button><button class="btn btn--outline" type="button" onclick="deleteFaculty(${f.id})">Delete</button></div>`; list.appendChild(item); }); }
function deleteFaculty(id){ if(!confirm('Delete this faculty?')) return; appState.faculty = appState.faculty.filter(f=>f.id!==id); updateFacultyList(); updateStatistics(); showAlert('Faculty deleted','success'); }
function editFaculty(id){ showAlert('Edit faculty: future enhancement','info'); }

function addSubject(){ const code=(document.getElementById('subject-code').value||'').trim(); const name=(document.getElementById('subject-name').value||'').trim(); const type=(document.getElementById('subject-type').value||'THEORY'); const hours=parseInt(document.getElementById('subject-hours').value||'4',10); if(!code||!name){ showAlert('Please fill subject code & name','error'); return; } if(appState.subjects.find(s=>s.code===code)){ showAlert('Subject code exists','error'); return; } appState.subjects.push({code,name,type,hoursPerWeek:hours,hours_per_week:hours}); updateSubjectsList(); document.getElementById('subject-code').value=''; document.getElementById('subject-name').value=''; showAlert('Subject added','success'); }
function editSubject(idx){ showAlert('Edit subject: future enhancement','info'); }
function deleteSubject(idx){ if(!confirm('Delete subject?')) return; appState.subjects.splice(idx,1); updateSubjectsList(); showAlert('Deleted','success'); }

function addRoom(){ const number=(document.getElementById('room-number').value||'').trim().toUpperCase(); const type=(document.getElementById('room-type').value||'REGULAR'); const capacity=parseInt(document.getElementById('room-capacity').value||'60',10); if(!number||!type){ showAlert('Please fill room number and type','error'); return; } if(appState.rooms.find(r=>r.number===number)){ showAlert('Room exists','error'); return; } appState.rooms.push({number,type,capacity}); updateRoomsList(); updateStatistics(); document.getElementById('room-number').value=''; showAlert('Room added','success'); }
function editRoom(idx){ showAlert('Edit room: future enhancement','info'); }
function deleteRoom(idx){ if(!confirm('Delete room?')) return; appState.rooms.splice(idx,1); updateRoomsList(); updateStatistics(); showAlert('Deleted room','success'); }

function addSection(){ const name=(document.getElementById('section-name').value||'').trim(); const dept=(document.getElementById('section-dept').value||'').trim(); const year=parseInt(document.getElementById('section-year').value||'4',10); const count=parseInt(document.getElementById('section-count').value||'60',10); if(!name||!dept){ showAlert('Please fill section name & department','error'); return; } appState.sections.push({name, department: dept, year, students: count}); if(appState.departments[dept] && !appState.departments[dept].sections.includes(name)){ appState.departments[dept].sections.push(name); } updateSectionsList(); updateDepartmentsList(); document.getElementById('section-name').value=''; showAlert('Section added','success'); }
function editSection(idx){ showAlert('Edit section: future enhancement','info'); }
function deleteSection(idx){ if(!confirm('Delete section?')) return; appState.sections.splice(idx,1); updateSectionsList(); showAlert('Deleted section','success'); }

/* ------------------------------
   Dashboard
   ------------------------------ */
let deptChart = null;
function initializeDashboard(){ updateStatistics(); initializeDepartmentChart(); }
function initializeDepartmentChart(){ const ctx = document.getElementById('departmentChart'); if(!ctx) return; const labels = Object.keys(appState.departments); const data = labels.map(code => appState.departments[code].sections.length); if(deptChart) deptChart.destroy(); deptChart = new Chart(ctx, { type:'pie', data:{ labels: labels.map((l,i)=>`${l} (${data[i]})`), datasets:[{data}] }, options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{position:'right'}}}}); }
function updateStatistics(){ document.getElementById('stat-departments').textContent = Object.keys(appState.departments).length; document.getElementById('stat-sections').textContent = appState.sections.length; document.getElementById('stat-faculty').textContent = appState.faculty.length; document.getElementById('stat-rooms').textContent = appState.rooms.length; }

/* ------------------------------
  Generation & assignments loader
  ------------------------------ */
async function loadTeachingAssignments(){
  try {
    const resp = await fetch('/api/load-assignments'); if(resp.ok){ appState.teachingAssignments = await resp.json(); console.log('Loaded assignments from backend'); return; }
  } catch(e){}
  try {
    const resp2 = await fetch('data/teaching_assignments.json'); if(resp2.ok){ appState.teachingAssignments = await resp2.json(); console.log('Loaded assignments from frontend/data'); return; }
  } catch(e){}
  appState.teachingAssignments = appState.teachingAssignments || {};
  console.log('Teaching assignments not found (client-only).');
}

function initializeGenerationSelectors(){
  const branchSel = document.getElementById('gen-branch'); const sectionSel = document.getElementById('gen-section'); if(!branchSel||!sectionSel) return;
  branchSel.innerHTML = ''; Object.keys(appState.departments).forEach(code=>{ const opt=document.createElement('option'); opt.value=code; opt.textContent=code; branchSel.appendChild(opt); });
  function refreshSections(){ sectionSel.innerHTML=''; const dept=appState.departments[branchSel.value]; if(!dept) return; (dept.sections||[]).forEach(s=>{ const opt=document.createElement('option'); opt.value=s; opt.textContent=s; sectionSel.appendChild(opt); }); }
  branchSel.addEventListener('change', refreshSections); if(branchSel.options.length){ branchSel.value = branchSel.options[0].value; refreshSections(); }
}

/* ------------------------------
   Client greedy scheduler (same logic)
   ------------------------------ */
function generateScheduleClient(){
  const year = document.getElementById('gen-year')?.value || '4';
  const sem  = document.getElementById('gen-sem')?.value  || '1';
  let branch = document.getElementById('gen-branch')?.value;
  let section = document.getElementById('gen-section')?.value;
  // fallback: if UI missing, choose first department/section
  if(!branch){
    const keys = Object.keys(appState.departments);
    branch = keys.length?keys[0]:null;
  }
  if(!section && branch && appState.departments[branch]) section = appState.departments[branch].sections?.[0];
  if(!branch || !section){ showAlert('Select branch & section','error'); return; }
  const key = `${branch}-${section}-${year}-${sem}`;
  const assignments = appState.teachingAssignments[key];
  if(!assignments || !assignments.length){ showAlert(`No fixed assignments for ${key}`,'error'); return; }

  const days = appState.timeStructure.days;
  const periods = appState.timeStructure.workingPeriods;
  const teacherBusy = {}; const roomBusy = {};
  function markBusy(fac, room, d, p){ teacherBusy[d]=teacherBusy[d]||{}; teacherBusy[d][p]=teacherBusy[d][p]||new Set(); roomBusy[d]=roomBusy[d]||{}; roomBusy[d][p]=roomBusy[d][p]||new Set(); if(fac && fac!=='â€”') teacherBusy[d][p].add(fac); if(room) roomBusy[d][p].add(room); }
  function isFree(fac, room, d, p){ const t=teacherBusy[d]?.[p]; const r=roomBusy[d]?.[p]; const tOk = !fac || fac==='â€”' || !t || !t.has(fac); const rOk = !room || !r || !r.has(room); return tOk && rOk; }

  Object.entries(appState.schedule || {}).forEach(([sec, sdata])=>{ days.forEach(d=> periods.forEach(p=>{ const slot = sdata[d]?.[p]; if(slot && !slot.spanCont){ markBusy(slot.faculty?.name || slot.faculty, slot.room?.number || slot.room, d, p); } })); });

  const regularRooms = appState.rooms.filter(r=>r.type==='REGULAR').map(r=>r.number);
  const labRooms = appState.rooms.filter(r=>r.type==='LAB').map(r=>r.number);
  const allRooms = appState.rooms.map(r=>r.number);
  function firstFreeRoom(pool, d, p){ for(const r of pool) if(isFree(null, r, d, p)) return r; return null; }
  const sectionSchedule = {}; days.forEach(d=> sectionSchedule[d] = {});

  function placeSubject(a){
    const faculty = a.faculty && a.faculty!=='â€”' ? {name:a.faculty} : null;
    const subj = appState.subjects.find(s=>s.code===a.subjectCode) || {code:a.subjectCode,name:a.subjectCode,type:a.type||'THEORY'};
    const needsConsecutive = (subj.type==='LAB' || a.type==='LAB');
    let toPlace = a.hoursPerWeek || a.hours_per_week || 1;
    outer:
    for(const d of days){
      for(let i=0;i<periods.length;i++){
        const p = periods[i];
        if(needsConsecutive){
          if(i+1>=periods.length) continue;
          const p2 = periods[i+1];
          if(sectionSchedule[d][p] || sectionSchedule[d][p2]) continue;
          const room = firstFreeRoom(labRooms.length?labRooms:allRooms,d,p);
          if(!room) continue;
          const ok = isFree(faculty?.name, room, d, p) && isFree(faculty?.name, room, d, p2);
          if(ok){
            sectionSchedule[d][p] = {subject:subj, faculty: faculty||{}, room:{number:room}, type:'LAB', span:2};
            sectionSchedule[d][p2] = {spanCont:true};
            markBusy(faculty?.name, room, d, p); markBusy(faculty?.name, room, d, p2);
            toPlace -= 2; if(toPlace<=0) break outer; i++;
          }
        } else {
          if(sectionSchedule[d][p]) continue;
          const room = firstFreeRoom(regularRooms,d,p) || firstFreeRoom(allRooms,d,p);
          if(!room) continue;
          if(!isFree(faculty?.name, room, d, p)) continue;
          sectionSchedule[d][p] = {subject:subj, faculty: faculty||{}, room:{number:room}, type: subj.type||'THEORY'};
          markBusy(faculty?.name, room, d, p);
          toPlace -= 1; if(toPlace<=0) break outer;
        }
      }
    }
    if(toPlace>0) console.warn('Left unplaced hours for', a.subjectCode, toPlace);
  }

  assignments.forEach(placeSubject);
  appState.schedule = appState.schedule || {};
  appState.schedule[section] = sectionSchedule;
  displayTimetable();
  showAlert(`Generated ${branch}-${section} (Year ${year}, Sem ${sem})`,'success');
}

/* ------------------------------
   Backend call
   ------------------------------ */
async function callBackendGenerate(){
  const year = document.getElementById('gen-year')?.value || '4';
  const sem  = document.getElementById('gen-sem')?.value  || '1';
  let branch = document.getElementById('gen-branch')?.value;
  let section = document.getElementById('gen-section')?.value;
  if(!branch){
    const keys = Object.keys(appState.departments);
    branch = keys.length?keys[0]:null;
  }
  if(!section && branch && appState.departments[branch]) section = appState.departments[branch].sections?.[0];
  if(!branch || !section){ showAlert('Select branch & section','error'); return; }
  const payload = {branch, section, year:Number(year), sem:Number(sem), mode:'backend'};
  // UI: show progress section if present
  const progressSection = document.getElementById('progress-section');
  if(progressSection) progressSection.classList.remove('hidden');
  setGenerateButtonEnabled(false);
  try {
    const resp = await fetch('/api/generate', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
    if(!resp.ok) throw new Error('Backend returned '+resp.status);
    const data = await resp.json();
    if(data && data.result && data.result.schedule){
      const sectionKey = `${branch}-${section}-${year}-${sem}`;
      let sectionSchedule = null;
      if(data.result.schedule[sectionKey]) sectionSchedule = data.result.schedule[sectionKey];
      else {
        const keys = Object.keys(data.result.schedule||{});
        if(keys.length===1) sectionSchedule = data.result.schedule[keys[0]];
      }
      if(!sectionSchedule){ showAlert('Backend returned no schedule for requested section','error'); return; }
      appState.schedule = appState.schedule || {};
      appState.schedule[section] = sectionSchedule;
      displayTimetable();
      showAlert('Schedule generated (backend)','success');
    } else {
      showAlert('Backend solver failed: '+(data?.result?.message || JSON.stringify(data)),'error');
    }
  } catch(err){
    console.error(err); showAlert('Error contacting backend: '+err.message,'error');
  } finally {
    if(progressSection) progressSection.classList.add('hidden');
    setGenerateButtonEnabled(true);
  }
}

/* ------------------------------
   Exports
   ------------------------------ */
function exportToExcel(){
  if(!appState.schedule || Object.keys(appState.schedule).length===0){ showAlert('Generate timetable first','error'); return; }
  const branch = document.getElementById('gen-branch')?.value || 'BR';
  const section = document.getElementById('gen-section')?.value || 'SEC';
  const year = document.getElementById('gen-year')?.value || '4';
  const sem = document.getElementById('gen-sem')?.value || '1';
  const sheetName = `${branch}-${section}`;
  const days = appState.timeStructure.days;
  const periodsMeta = appState.timeStructure.periods;
  const working = appState.timeStructure.workingPeriods;

  const aoa = [];
  aoa.push([`HYDERABAD INSTITUTE OF TECHNOLOGY & MANAGEMENT`]);
  aoa.push([`CLASS TIME TABLE â€“ A.Y â€“ ${new Date().getFullYear()}-${String(new Date().getFullYear()+1).slice(-2)}`]);
  aoa.push([`Year ${year} / Sem ${sem} â€“ ${branch} - ${section}`]);
  aoa.push(['PERIOD / DAY', ...working.map(pid=>{
    const p = periodsMeta.find(x=>x.id===pid) || {name:pid,start_time:'',end_time:''};
    return `${p.name} ${p.start_time||''}-${p.end_time||''}`;
  })]);

  const secSchedule = appState.schedule[section] || {};
  days.forEach(d=>{
    const row=[d];
    working.forEach(pid=>{
      const slot = (secSchedule[d] || {})[pid];
      if(!slot){ row.push(''); return; }
      if(slot.spanCont){ row.push(''); return; }
      if(Array.isArray(slot)){
        row.push(slot.map(it=>`${it.subject} / ${it.faculty||''} / ${it.room||''}`).join('\n'));
      } else {
        row.push([slot.subject?.code || slot.subject || '', slot.faculty?.name || slot.faculty || '', slot.room?.number || slot.room || ''].filter(Boolean).join('\n'));
      }
    });
    aoa.push(row);
  });

  const ws = XLSX.utils.aoa_to_sheet(aoa);
  ws['!merges'] = [{ s:{r:0,c:0}, e:{r:0,c:working.length} }, { s:{r:1,c:0}, e:{r:1,c:working.length} }, { s:{r:2,c:0}, e:{r:2,c:working.length} }];
  ws['!cols'] = [{wch:18}].concat(working.map(()=>({wch:26})));
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, sheetName);
  const fname = `${sheetName}-Y${year}-S${sem}.xlsx`;
  XLSX.writeFile(wb, fname);
  showAlert('Excel exported: '+fname,'success');
}

function exportToPDF(){
  const branch = document.getElementById('gen-branch')?.value || 'BR';
  const section = document.getElementById('gen-section')?.value || 'SEC';
  const html = buildPrintableTimetableHTML(branch, section);
  const w = window.open('', '_blank');
  w.document.write(html);
  w.document.close();
  w.focus();
  w.print();
}

function buildPrintableTimetableHTML(branch, section){
  const days = appState.timeStructure.days;
  const working = appState.timeStructure.workingPeriods;
  const secSchedule = appState.schedule[section] || {};
  let rows = '';
  for(const d of days){
    rows += `<tr><td style="padding:6px;border:1px solid #ccc;width:120px;"><strong>${d}</strong></td>`;
    for(const pid of working){
      const slot = secSchedule[d]?.[pid];
      let txt = '';
      if(!slot) txt = '';
      else if(slot.spanCont) txt = '';
      else if(Array.isArray(slot)) txt = slot.map(it=>`${it.subject} / ${it.faculty || ''} / ${it.room||''}`).join('<br>');
      else txt = `${slot.subject?.code || slot.subject || ''}<br>${slot.faculty?.name || slot.faculty || ''}<br>${slot.room?.number || slot.room || ''}`;
      rows += `<td style="padding:6px;border:1px solid #ccc;">${txt}</td>`;
    }
    rows += `</tr>`;
  }
  const html = `
    <html><head><title>Timetable ${branch}-${section}</title>
    <style>body{font-family:Arial;font-size:12px}table{border-collapse:collapse;width:100%}td{vertical-align:top}</style>
    </head><body>
    <h2>HYDERABAD INSTITUTE OF TECHNOLOGY & MANAGEMENT</h2>
    <h3>Timetable â€” ${branch} - ${section}</h3>
    <table>${rows}</table>
    </body></html>`;
  return html;
}

/* ------------------------------
   Display timetable
   ------------------------------ */
function displayTimetable(){
  // Support two targets:
  // 1) a container with id 'timetable-grid' (original script)
  // 2) a table with tbody id 'timetable-body' (your HTML)
  const days = appState.timeStructure.days;
  const periods = appState.timeStructure.workingPeriods;
  const periodsMeta = appState.timeStructure.periods;

  const selectedSection = document.getElementById('gen-section')?.value || (() => {
    // fallback: use first key in schedule
    const sKeys = Object.keys(appState.schedule||{});
    return sKeys.length ? sKeys[0] : null;
  })();

  const secSchedule = appState.schedule[selectedSection];

  // If timetable-body exists in the HTML, populate it
  const tbody = document.getElementById('timetable-body');
  if(tbody){
    tbody.innerHTML = '';
    if(!selectedSection){ tbody.innerHTML = `<tr><td colspan="${periods.length+1}">Select a branch & section and generate timetable.</td></tr>`; return; }
    if(!secSchedule){ tbody.innerHTML = `<tr><td colspan="${periods.length+1}">No generated timetable for the selected section.</td></tr>`; return; }

    days.forEach(d=>{
      const tr = document.createElement('tr');
      const tdDay = document.createElement('td'); tdDay.innerHTML = `<strong>${d}</strong>`; tr.appendChild(tdDay);
      periods.forEach(pid=>{
        const td = document.createElement('td');
        const slot = secSchedule[d]?.[pid];
        if(!slot) td.innerHTML = `<div class="muted">Free</div>`;
        else if(slot.spanCont) td.innerHTML = '';
        else {
          if(Array.isArray(slot)){
            td.innerHTML = slot.map(it=>`<div class="slot-subject">${it.subject}</div><div class="slot-faculty">${it.faculty||''}</div><div class="slot-room">${it.room||''}</div>`).join('<hr/>');
          } else {
            td.innerHTML = `<div class="slot-subject">${slot.subject?.code || slot.subject || ''}</div><div class="slot-faculty">${slot.faculty?.name || slot.faculty || ''}</div><div class="slot-room">${slot.room?.number || slot.room || ''}</div>`;
          }
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    return;
  }

  // Otherwise try timetable-grid route (legacy)
  const grid = document.getElementById('timetable-grid');
  if(!grid) return;
  grid.innerHTML='';

  if(!selectedSection){ grid.innerHTML = '<p class="muted">Select a branch & section and generate timetable.</p>'; return; }
  if(!secSchedule){ grid.innerHTML = '<p class="muted">No generated timetable for the selected section.</p>'; return; }

  const table = document.createElement('table'); table.className='timetable-table';
  const thead = document.createElement('thead'); const thr = document.createElement('tr');
  const th0 = document.createElement('th'); th0.textContent='DAY / PERIOD'; thr.appendChild(th0);
  periods.forEach(pid=>{ const th = document.createElement('th'); const pmeta = periodsMeta.find(x=>x.id===pid) || {name:pid}; th.innerHTML = `${pmeta.name}<br><small>${pmeta.start_time||''}-${pmeta.end_time||''}</small>`; thr.appendChild(th); });
  thead.appendChild(thr); table.appendChild(thead);

  const tbody2 = document.createElement('tbody');
  days.forEach(d=>{
    const tr = document.createElement('tr');
    const tdDay = document.createElement('td'); tdDay.innerHTML = `<strong>${d}</strong>`; tr.appendChild(tdDay);
    periods.forEach(pid=>{
      const td = document.createElement('td');
      const slot = secSchedule[d]?.[pid];
      if(!slot) td.innerHTML = `<div class="muted">Free</div>`;
      else if(slot.spanCont) td.innerHTML = '';
      else {
        if(Array.isArray(slot)){
          td.innerHTML = slot.map(it=>`<div class="slot-subject">${it.subject}</div><div class="slot-faculty">${it.faculty||''}</div><div class="slot-room">${it.room||''}</div>`).join('<hr/>');
        } else {
          td.innerHTML = `<div class="slot-subject">${slot.subject?.code || slot.subject || ''}</div><div class="slot-faculty">${slot.faculty?.name || slot.faculty || ''}</div><div class="slot-room">${slot.room?.number || slot.room || ''}</div>`;
        }
      }
      tr.appendChild(td);
    });
    tbody2.appendChild(tr);
  });
  table.appendChild(tbody2);
  grid.appendChild(table);
}

/* ------------------------------
   Sample loader & alerts
   ------------------------------ */
async function loadSampleData(){
  showAlert('Loading sample data (best-effort)...','info',2000);
  // optional remote fetching (best-effort)
  updateStatistics();
  showAlert('Sample data loaded (if available).','success');
}

function showAlert(message, type='info', timeout=3500){
  const container = document.getElementById('alert-container');
  if(!container){
    // fallback: console + built-in alert for visibility
    console.log(`[${type.toUpperCase()}] ${message}`);
    if(type==='error') { /* don't block with alert in normal flow */ }
    return;
  }
  const el = document.createElement('div'); el.className = 'alert ' + (type||'info');
  const text = document.createElement('div'); text.textContent = message;
  const close = document.createElement('button'); close.className='close'; close.type='button'; close.innerHTML='âœ•'; close.setAttribute('aria-label','Close alert');
  close.onclick = ()=>{ try{ container.removeChild(el); }catch(e){} };
  el.appendChild(text); el.appendChild(close); container.appendChild(el);
  if(timeout>0) setTimeout(()=>{ try{ if(container.contains(el)){ el.remove(); } }catch(e){} }, timeout);
}

/* ------------------------------
   Small UI helpers (compatibility)
   ------------------------------ */
function setGenerateButtonEnabled(enabled){
  const ids = ['btn-generate','generate-btn','btn-generate-main'];
  ids.forEach(id=>{
    const el = document.getElementById(id);
    if(el) el.disabled = !enabled;
  });
  // also toggle a CSS class for visual disabled state if desired
}

function generateSchedule(){
  // wrapper that respects algorithm selection in UI (if present)
  const algo = document.getElementById('algorithm-select')?.value || 'basic';
  if(algo === 'advanced'){
    // call backend solver
    callBackendGenerate();
  } else {
    // client-side generator
    generateScheduleClient();
  }
}

/* ------------------------------
   Expose functions for inline handlers
   ------------------------------ */
window.switchTab = switchTab;
window.switchDataSection = switchDataSection;
window.addDepartment = addDepartment;
window.addFaculty = addFaculty;
window.addSubject = addSubject;
window.addRoom = addRoom;
window.addSection = addSection;
window.loadSampleData = loadSampleData;
window.generateScheduleClient = generateScheduleClient;
window.callBackendGenerate = callBackendGenerate;
window.exportToExcel = exportToExcel;
window.exportToPDF = exportToPDF;
window.displayTimetable = displayTimetable;
window.editDepartment = editDepartment;
window.deleteDepartment = deleteDepartment;
window.generateSchedule = generateSchedule; // new compatibility wrapper
let currentSchedule = null;

// Render timetable into results table
function displayTimetable(schedule) {
    currentSchedule = schedule;
    const tbody = document.getElementById("timetable-body");
    tbody.innerHTML = "";

    const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
    const periods = ["P1", "P2", "P3", "P4", "P5", "P6"];

    periods.forEach(period => {
        const tr = document.createElement("tr");

        const timeCell = document.createElement("td");
        timeCell.textContent = period;
        tr.appendChild(timeCell);

        days.forEach(day => {
            const td = document.createElement("td");
            const slot = schedule?.[day]?.[period];
            if (slot && typeof slot === "object") {
                td.innerHTML = `<b>${slot.subject}</b><br>${slot.teacher}<br><i>${slot.room}</i>`;
            } else {
                td.textContent = slot || "-";
            }
            tr.appendChild(td);
        });

        tbody.appendChild(tr);
    });
}

// Export to Excel
function exportToExcel() {
    if (!currentSchedule) return alert("Generate a schedule first!");
    const wb = XLSX.utils.book_new();
    const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
    const periods = ["P1", "P2", "P3", "P4", "P5", "P6"];

    const data = [["Time/Day", ...days]];
    periods.forEach(p => {
        const row = [p];
        days.forEach(d => {
            const slot = currentSchedule?.[d]?.[p];
            row.push(slot ? `${slot.subject}\n${slot.teacher}\n${slot.room}` : "-");
        });
        data.push(row);
    });

    const ws = XLSX.utils.aoa_to_sheet(data);
    XLSX.utils.book_append_sheet(wb, ws, "Schedule");
    XLSX.writeFile(wb, "schedule.xlsx");
}

// Export to PDF
function exportToPDF() {
    if (!currentSchedule) return alert("Generate a schedule first!");
    const printContents = document.getElementById("timetable").outerHTML;
    const w = window.open("", "", "width=900,height=700");
    w.document.write("<html><head><title>Schedule</title>");
    w.document.write("<style>table{border-collapse:collapse;width:100%}th,td{border:1px solid #000;padding:6px;text-align:center}</style>");
    w.document.write("</head><body>");
    w.document.write("<h2>College Timetable</h2>");
    w.document.write(printContents);
    w.document.write("</body></html>");
    w.document.close();
    w.print();
}