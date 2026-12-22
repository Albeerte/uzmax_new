/* Source-backed hospital guide. Render all configuration and upstream text escaped. */
(() => {
  const state = {data:null, loading:null, floor:1, doctor:1, route:null, routeRequest:0,
    medicinePage:1, medicineQuery:'', medicineRequest:0, pending:new Map(), rendered:new Set()};
  const el = id => document.getElementById(id);
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const url = value => { try { const parsed = new URL(value); return parsed.protocol === 'https:' ? parsed.href : '#'; } catch { return '#'; } };
  const sourceLinks = sources => `<div class="hospital-sources">${sources.map(source => source.url
    ? `<a href="${escape(url(source.url))}" target="_blank" rel="noopener noreferrer">${escape(source.title)} ↗</a>`
    : `<span>${escape(source.title)}</span>`).join('')}</div>`;
  const sourcesFor = ids => state.data.medical.sources.filter(source => ids.includes(source.id));

  async function load(force=false) {
    if (state.loading) return state.loading;
    if (state.data && !force) return state.data;
    state.loading = (async () => {
      const response = await fetch('/api/hospital');
      if (!response.ok) throw new Error('Shifoxona ma’lumoti ochilmadi');
      const data = await response.json();
      if (!data.ok) throw new Error(data.message || 'Ma’lumot topilmadi');
      state.data = data;
      const hospital = data.hospital;
      el('hospital-name').textContent = hospital.name;
      el('hospital-origin').textContent = 'RoboMed: ' + hospital.robot_location.label;
      el('hospital-demo').textContent = hospital.is_demo
        ? 'NAMUNAVIY SHIFOXONA · Shifokorlar, xonalar va yo‘llar namuna. Haqiqiy shifoxona ma’lumotlarini Sozlash bo‘limida kiriting.'
        : 'Muassasa ma’lumotlari operator tomonidan kiritilgan. O‘zgarishlarni registratura bilan tekshiring.';
      el('hospital-floors').innerHTML = hospital.floors.map(floor => `<button class="hospital-floor" data-floor="${Number(floor.id)}" aria-pressed="${floor.id === state.floor}">${escape(floor.label)}</button>`).join('');
      el('hospital-doctor-list').innerHTML = hospital.doctors.map(doctor => `<button class="hospital-doctor" data-doctor="${Number(doctor.id)}" aria-pressed="false"><strong>${escape(doctor.name)}</strong><small>${escape(doctor.specialty)} · ${Number(doctor.floor)}-qavat · ${escape(doctor.room)}</small></button>`).join('');
      el('hospital-rules').innerHTML = `<div class="hospital-reference-grid">${hospital.rules.map((rule,index) => `<article class="hospital-reference"><h2>${index+1}. ${escape(rule.title)}</h2><p>${escape(rule.text)}</p></article>`).join('')}</div>`;
      el('hospital-aid').innerHTML = `<p class="hospital-notice" style="margin-bottom:12px">Umumiy birinchi yordam ma’lumoti. Favqulodda holatda 103 yoki yoningizdagi tibbiyot xodimi. Ushbu bo‘lim muassasa shifokori tomonidan hali tasdiqlanmagan.</p><div class="hospital-reference-grid">${data.medical.first_aid.map(card => `<article class="hospital-reference"><h2>${escape(card.title)}</h2>${card.emergency ? '<span class="medicine-tag rx">Xavfli holatda 103</span>' : ''}<ol>${card.steps.map(step => `<li>${escape(step)}</li>`).join('')}</ol><div class="hospital-caution">${card.avoid.map(text => `<p>${escape(text)}</p>`).join('')}</div>${sourceLinks(sourcesFor(card.source_ids))}</article>`).join('')}</div>`;
      fillEditor();
      await selectDoctor(state.doctor, false);
      return data;
    })();
    try { return await state.loading; }
    catch (error) { el('hospital-map').textContent = error.message; throw error; }
    finally { state.loading = null; }
  }

  function svg(route, floor, miniature=false) {
    const hospital = state.data.hospital;
    const nodes = new Map(hospital.nodes.map(node => [node.id,node]));
    const paths = hospital.edges.filter(edge => nodes.get(edge.a)?.floor===floor && nodes.get(edge.b)?.floor===floor).map(edge => {
      const a=nodes.get(edge.a), b=nodes.get(edge.b);
      return `<path d="M${Number(a.x)},${Number(a.y)} L${Number(b.x)},${Number(b.y)}" fill="none" stroke="#e2e8f0" stroke-width="45" stroke-linecap="round"/>`;
    }).join('');
    const highlighted = (route?.edges || []).map(edge => {
      const a=nodes.get(edge.a), b=nodes.get(edge.b);
      return a?.floor===floor && b?.floor===floor ? `<path d="M${Number(a.x)},${Number(a.y)} L${Number(b.x)},${Number(b.y)}" fill="none" stroke="#0284c7" stroke-width="9" stroke-linecap="round"/>` : '';
    }).join('');
    const rooms = hospital.rooms.filter(room => room.floor===floor).map(room => {
      const selected=String(route?.target.room)===String(room.id);
      const label = String(room.name);
      return `<g ${miniature ? '' : `class="hospital-room" role="button" tabindex="0" data-doctor="${Number(room.doctor_id)}"`} aria-label="${escape(room.label+' '+room.name)}"><rect x="${Number(room.x)}" y="${Number(room.y)}" width="${Number(room.width)}" height="${Number(room.height)}" rx="14" fill="${selected ? '#e0f2fe' : '#fff'}" stroke="${selected ? '#0284c7' : '#cbd5e1'}" stroke-width="${selected ? 4 : 2}"/><text x="${Number(room.x)+16}" y="${Number(room.y)+39}" font-size="27" font-weight="750" fill="#0f172a">${escape(room.id)}</text><text x="${Number(room.x)+16}" y="${Number(room.y)+70}" font-size="14" fill="#475569">${escape(label.slice(0,26))}</text>${label.length>26 ? `<text x="${Number(room.x)+16}" y="${Number(room.y)+91}" font-size="14" fill="#475569">${escape(label.slice(26,52))}</text>` : ''}</g>`;
    }).join('');
    const origin=nodes.get(hospital.robot_location.node);
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 575" role="img" aria-label="${floor}-qavat xaritasi${hospital.is_demo ? ' — namuna' : ''}"><rect x="10" y="15" width="980" height="545" rx="24" fill="#f8fbff" stroke="#e2e8f0" stroke-width="2"/>${paths}${rooms}<rect x="350" y="370" width="90" height="53" rx="8" fill="#f1f5f9" stroke="#cbd5e1"/><text x="395" y="401" text-anchor="middle" fill="#64748b" font-size="15">Zina</text><rect x="500" y="370" width="90" height="53" rx="8" fill="#e0f2fe" stroke="#7dd3fc"/><text x="545" y="401" text-anchor="middle" fill="#0369a1" font-size="15">Lift ↕</text>${highlighted}${origin?.floor===floor ? `<circle cx="${Number(origin.x)}" cy="${Number(origin.y)}" r="13" fill="#16a34a" stroke="white" stroke-width="5"/><text x="${Number(origin.x)+24}" y="${Number(origin.y)+6}" font-size="18" fill="#15803d">Siz shu yerdasiz</text>` : ''}<text x="30" y="44" font-size="13" fill="#64748b">${floor}-QAVAT${hospital.is_demo ? ' · NAMUNAVIY XARITA' : ''}</text></svg>`;
  }

  function drawMap() {
    if (!state.data) return;
    el('hospital-map').innerHTML=svg(state.route,state.floor);
    el('hospital-floors').querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(Number(button.dataset.floor)===state.floor)));
  }

  async function selectDoctor(id, changeFloor=true) {
    if (!state.data) return;
    const doctor=state.data.hospital.doctors.find(doctor => doctor.id===Number(id)) || state.data.hospital.doctors[0];
    state.doctor=doctor.id;
    const request=++state.routeRequest;
    el('hospital-selection').textContent='Yo‘l hisoblanmoqda…';
    try {
      const response=await fetch('/api/hospital/route?doctor_id='+doctor.id+'&accessible=true');
      const data=await response.json();
      if (request!==state.routeRequest) return;
      if (!response.ok || !data.ok) throw new Error(data.message || 'Yo‘l topilmadi');
      state.route=data.route;
      if (changeFloor) state.floor=doctor.floor;
      el('hospital-selection').innerHTML=`<span class="hospital-eyebrow">${data.route.is_demo ? 'Namunaviy yo‘nalish' : 'Yo‘nalish'}</span><h2>${escape(doctor.name)}</h2><p>${escape(doctor.specialty)}<br><strong>${doctor.floor}-qavat · ${escape(doctor.room)}</strong></p><ol class="hospital-route-steps">${data.route.instructions.map(step => `<li>${escape(step)}</li>`).join('')}</ol><p>${doctor.phone ? 'Telefon: '+escape(doctor.phone) : 'Telefon raqami kiritilmagan.'}</p><p style="margin-top:7px">Liftli yo‘l · Masofalar masshtabda berilmagan.</p>`;
      el('hospital-doctor-list').querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed',String(Number(button.dataset.doctor)===doctor.id)));
      drawMap();
    } catch (error) { if (request===state.routeRequest) el('hospital-selection').textContent=error.message; }
  }

  function tab(name) {
    document.querySelectorAll('.hospital-panel').forEach(panel => panel.classList.toggle('active',panel.id==='hospital-panel-'+name));
    el('hospital-tabs').querySelectorAll('button').forEach(button => {
      const active=button.dataset.hospitalTab===name;
      button.classList.toggle('btn-blue',active); button.classList.toggle('btn-ghost',!active);
      button.setAttribute('aria-selected',String(active));
    });
    if (name==='medicines' && !el('medicine-results').dataset.loaded) searchMedicines('',1);
  }

  async function searchMedicines(query, page=1) {
    const request=++state.medicineRequest;
    state.medicineQuery=String(query).trim(); state.medicinePage=page;
    el('medicine-results').innerHTML='<p class="hospital-loading">Rasmiy reyestrdan qidirilmoqda…</p>';
    el('medicine-previous').disabled=el('medicine-next').disabled=true;
    try {
      const response=await fetch('/api/medicines?search='+encodeURIComponent(state.medicineQuery)+'&page='+page);
      const data=await response.json();
      if (request!==state.medicineRequest) return;
      if (!data.ok || !response.ok) throw new Error(data.message || 'Qidiruv ishlamadi');
      el('medicine-results').dataset.loaded='1';
      const when=new Date(data.fetched_at).toLocaleString('uz-UZ');
      el('medicine-count').textContent=`${data.count.toLocaleString()} ta reyestr yozuvi · ${page}-sahifa${data.stale ? ' · ESKI KESH' : ''}`;
      el('medicine-updated').textContent=`${data.cached ? 'Saqlangan sahifa' : 'Olingan vaqt'}: ${when}${data.search_term!==data.query ? ' · Qidiruv: '+data.search_term : ''}`;
      el('medicine-previous').disabled=!data.has_previous;
      el('medicine-next').disabled=!data.has_next;
      el('medicine-results').innerHTML=(data.offline_notice ? `<p class="hospital-notice" style="margin-bottom:10px">${escape(data.offline_notice)}</p>` : '')+`<div class="hospital-reference-grid">${data.results.map(item => `<article class="medicine-card"><h2>${escape(item.name)}</h2><p>Faol modda: ${escape(item.inn || 'Ko‘rsatilmagan')}<br>Shakl: ${escape(item.form)}<br><strong>Mahsulot kuchi: ${escape(item.strength || 'Ko‘rsatilmagan')}</strong></p><p>${escape(item.manufacturer)} · ${escape(item.country)}</p><span class="medicine-tag rx">${escape(item.prescription_status)}</span><span class="medicine-tag">${item.active===true ? 'Reyestrda faol' : item.active===false ? 'Faol emas' : 'Holati kiritilmagan'}</span><p style="margin-top:7px">Guvohnoma: ${escape(item.certificate)}${item.expires ? '<br>Amal qilish sanasi: '+escape(item.expires) : ''}</p>${sourceLinks([{title:'Rasmiy reyestr yozuvi',url:item.source_url}])}</article>`).join('')}</div>`+(data.results.length ? '' : '<p class="hospital-loading">Bu nom bo‘yicha yozuv topilmadi. Faol modda yoki kirillcha nom bilan ham qidiring.</p>');
    } catch (error) { if (request===state.medicineRequest) {el('medicine-results').textContent=error.message; el('medicine-count').textContent='Ma’lumot olinmadi';} }
  }

  function fillEditor() {
    const hospital=state.data.hospital;
    el('hospital-edit-name').value=hospital.name;
    el('hospital-edit-phone').value=hospital.phone || '';
    el('hospital-edit-address').value=hospital.address || '';
    el('hospital-edit-demo').checked=hospital.is_demo;
    el('hospital-edit-doctors').innerHTML=hospital.doctors.map(doctor => `<tr data-doctor-id="${doctor.id}"><td><input class="inp" data-field="name" value="${escape(doctor.name)}" aria-label="${escape(doctor.room)} shifokor ismi"></td><td><input class="inp" data-field="specialty" value="${escape(doctor.specialty)}" aria-label="Mutaxassislik"></td><td>${doctor.floor}-qavat<br>${escape(doctor.room)}</td><td><input class="inp" data-field="phone" value="${escape(doctor.phone || '')}" placeholder="Haqiqiy telefon" aria-label="${escape(doctor.name)} telefoni"></td></tr>`).join('');
    el('hospital-json').value=JSON.stringify(hospital,null,2);
  }

  async function save(advanced=false) {
    const status=el('hospital-save-status');
    try {
      const config=advanced ? JSON.parse(el('hospital-json').value) : structuredClone(state.data.hospital);
      if (!advanced) {
        config.name=el('hospital-edit-name').value.trim(); config.phone=el('hospital-edit-phone').value.trim() || null;
        config.address=el('hospital-edit-address').value.trim(); config.is_demo=el('hospital-edit-demo').checked;
        el('hospital-edit-doctors').querySelectorAll('tr').forEach(row => {
          const doctor=config.doctors.find(item => item.id===Number(row.dataset.doctorId));
          row.querySelectorAll('input').forEach(input => doctor[input.dataset.field]=input.value.trim() || null);
          doctor.is_demo=config.is_demo;
        });
      }
      status.textContent='Saqlanmoqda…';
      const response=await fetch('/api/settings/hospital',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(config)});
      const result=await response.json();
      if (!response.ok || !result.ok) throw new Error(result.message || 'Saqlanmadi');
      await load(true); status.textContent='Saqlandi. Chat va xarita yangilandi.';
    } catch (error) { status.textContent=error.message; }
  }

  async function openMap(doctorId) { await load(); showPage('hospital'); tab('map'); await selectDoctor(doctorId); }

  async function renderGuidance(responseId) {
    const guidance=state.pending.get(responseId);
    if (!guidance || state.rendered.has(responseId)) return;
    state.rendered.add(responseId); state.pending.delete(responseId);
    const container=el('chat-box');
    const card=document.createElement('div'); card.className='hospital-guidance'; card.dataset.intent=guidance.intent;
    card.innerHTML=(guidance.intent==='emergency' ? '<strong>103 · Shoshilinch yordam</strong>' : guidance.intent==='rag' ? '<strong>Tayanch manbalar</strong>' : '')+
      (guidance.route ? `<p>${guidance.is_demo ? 'Namunaviy yo‘nalish · ' : ''}${guidance.route.target.floor}-qavat · ${escape(guidance.route.target.room)}-xona</p><button class="btn btn-blue" data-guidance-doctor="${Number(guidance.route.target.doctor_id)}">Xaritada yo‘lni ko‘rish →</button>` : '')+
      (guidance.intent==='medicine' ? '<button class="btn btn-blue" data-guidance-tab="medicines">Rasmiy dori reyestrini ochish →</button>' : '')+
      (['first_aid','rules'].includes(guidance.intent) ? `<button class="btn btn-ghost" data-guidance-tab="${guidance.intent==='rules' ? 'rules' : 'aid'}">To‘liq ma’lumotni ochish →</button>` : '')+
      (guidance.intent==='symptom_followup' && guidance.sources?.length
        ? '<details><summary>Manbalar</summary>'+sourceLinks(guidance.sources)+'</details>'
        : sourceLinks(guidance.sources || []));
    if (!card.textContent.trim()) return;
    container.appendChild(card); container.scrollTop=container.scrollHeight;
    card.addEventListener('click', async event => {
      const button=event.target.closest('button'); if (!button) return;
      if (button.dataset.guidanceDoctor) await openMap(Number(button.dataset.guidanceDoctor));
      else if (button.dataset.guidanceTab) {await load(); showPage('hospital'); tab(button.dataset.guidanceTab);}
    });
    if (guidance.route) {
      try {await load(); if (card.isConnected) {card.insertAdjacentHTML('afterbegin',svg(guidance.route,guidance.route.target.floor,true)); container.scrollTop=container.scrollHeight;}} catch {}
    }
  }

  function init() {
    el('hospital-tabs').addEventListener('click', event => {const button=event.target.closest('[data-hospital-tab]'); if (button) tab(button.dataset.hospitalTab);});
    el('hospital-floors').addEventListener('click', event => {const button=event.target.closest('[data-floor]'); if (button) {state.floor=Number(button.dataset.floor); drawMap();}});
    const select=event => {const button=event.target.closest('[data-doctor]'); if (button) selectDoctor(Number(button.dataset.doctor));};
    el('hospital-map').addEventListener('click',select);
    el('hospital-map').addEventListener('keydown',event => {if (event.key==='Enter' || event.key===' ') {event.preventDefault(); select(event);}});
    el('hospital-doctor-list').addEventListener('click',select);
    el('medicine-form').addEventListener('submit',event => {event.preventDefault(); searchMedicines(el('medicine-search').value,1);});
    el('medicine-previous').addEventListener('click',() => searchMedicines(state.medicineQuery,state.medicinePage-1));
    el('medicine-next').addEventListener('click',() => searchMedicines(state.medicineQuery,state.medicinePage+1));
    el('hospital-save').addEventListener('click',() => save());
    el('hospital-save-json').addEventListener('click',() => save(true));
  }
  window.HospitalUI={load,openMap,tab,onGuidance(message) {state.pending.set(message.response_id,message.guidance); if (state.pending.size>10) state.pending.delete(state.pending.keys().next().value);},renderGuidance,
    resetChat() {state.pending.clear(); state.rendered.clear();}};
  document.addEventListener('DOMContentLoaded',init);
})();
