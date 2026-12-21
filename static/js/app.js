document.querySelectorAll('[data-year-pagination]').forEach(panel => {
  if (panel.querySelector('.review-subject-list')) return;
  const rows = Array.from(panel.querySelectorAll('tbody tr[data-year]'));
  const yearButtons = Array.from(panel.querySelectorAll('.year-page'));
  const entryNav = panel.querySelector('.year-entry-pagination');
  const searchInput = panel.querySelector('#subjectSearch');
  const empty = panel.querySelector('.year-empty');
  let currentYear = 1;
  let currentPage = 1;

  function renderYearPage() {
    const query = searchInput ? searchInput.value.trim().toLowerCase() : '';
    const matching = rows.filter(row => row.dataset.year === String(currentYear) &&
      (!query || row.textContent.toLowerCase().includes(query) || (row.dataset.search || '').includes(query)));
    const totalPages = Math.max(1, Math.ceil(matching.length / 10));
    currentPage = Math.min(currentPage, totalPages);

    rows.forEach(row => {
      row.hidden = true;
      row.style.display = 'none';
    });
    matching.slice((currentPage - 1) * 10, currentPage * 10).forEach(row => {
      row.hidden = false;
      row.style.display = '';
    });
    if (empty) empty.hidden = matching.length > 0;

    if (!entryNav) return;
    const showPagination = matching.length >= 10;
    entryNav.hidden = !showPagination;
    entryNav.style.display = showPagination ? '' : 'none';
    entryNav.innerHTML = '';
    if (!showPagination) return;

    for (let number = 1; number <= totalPages; number++) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `pagination-button${number === currentPage ? ' is-active' : ''}`;
      if (number === currentPage) button.setAttribute('aria-current', 'page');
      button.textContent = number;
      button.addEventListener('click', () => {
        currentPage = number;
        renderYearPage();
      });
      entryNav.appendChild(button);
    }
  }

  yearButtons.forEach(button => {
    button.addEventListener('click', () => {
      yearButtons.forEach(item => {
        item.classList.remove('is-active');
        item.removeAttribute('aria-current');
      });
      button.classList.add('is-active');
      button.setAttribute('aria-current', 'page');
      currentYear = Number(button.dataset.year);
      currentPage = 1;
      renderYearPage();
    });
  });
  if (searchInput) {
    searchInput.addEventListener('input', () => {
      currentPage = 1;
      renderYearPage();
    });
  }
  renderYearPage();
});

document.querySelectorAll('.review-layout [data-year-pagination]').forEach(panel => {
  const rows = Array.from(panel.querySelectorAll('.review-subject-list [data-year]'));
  const yearButtons = Array.from(panel.querySelectorAll('.year-page'));
  const entryNav = panel.querySelector('.review-checklist-entry-pagination');
  const empty = panel.querySelector('.year-empty');
  let currentYear = 1;
  let currentEntryPage = 1;

  function renderChecklist() {
    const matching = rows.filter(row => row.dataset.year === String(currentYear));
    const totalPages = Math.max(1, Math.ceil(matching.length / 10));
    if (currentEntryPage > totalPages) currentEntryPage = totalPages;

    rows.forEach(row => {
      row.hidden = true;
      row.style.display = 'none';
    });
    matching.slice((currentEntryPage - 1) * 10, currentEntryPage * 10).forEach(row => {
      row.hidden = false;
      row.style.display = '';
    });

    if (empty) empty.hidden = matching.length !== 0;
    if (!entryNav) return;
    const showPagination = matching.length >= 10;
    entryNav.hidden = !showPagination;
    entryNav.style.display = showPagination ? '' : 'none';
    entryNav.innerHTML = '';
    if (!showPagination) return;
    for (let number = 1; number <= totalPages; number++) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `pagination-button${number === currentEntryPage ? ' is-active' : ''}`;
      if (number === currentEntryPage) button.setAttribute('aria-current', 'page');
      button.textContent = number;
      button.addEventListener('click', () => {
        currentEntryPage = number;
        renderChecklist();
      });
      entryNav.appendChild(button);
    }
  }

  yearButtons.forEach(button => {
    button.addEventListener('click', () => {
      yearButtons.forEach(item => {
        item.classList.remove('is-active');
        item.removeAttribute('aria-current');
      });
      button.classList.add('is-active');
      button.setAttribute('aria-current', 'page');
      currentYear = Number(button.dataset.year);
      currentEntryPage = 1;
      renderChecklist();
    });
  });
  renderChecklist();
});

document.querySelectorAll('[data-history-pagination]').forEach(panel => {
  const rows = Array.from(panel.querySelectorAll('[data-history-row]'));
  const nav = panel.querySelector('.history-pagination');
  if (rows.length < 10) {
    if (nav) {
      nav.hidden = true;
      nav.style.display = 'none';
    }
    return;
  }
  let currentPage = 1;
  const totalPages = Math.ceil(rows.length / 10);
  function render() {
    rows.forEach((row, index) => {
      const hidden = index < (currentPage - 1) * 10 || index >= currentPage * 10;
      row.hidden = hidden;
      row.style.display = hidden ? 'none' : '';
    });
    nav.hidden = false;
    nav.style.display = '';
    nav.innerHTML = '';
    for (let number = 1; number <= totalPages; number++) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `pagination-button${number === currentPage ? ' is-active' : ''}`;
      if (number === currentPage) button.setAttribute('aria-current', 'page');
      button.textContent = number;
      button.addEventListener('click', () => {
        currentPage = number;
        render();
      });

      nav.appendChild(button);
    }
  }
  render();
});

const gradeRecordsSection = document.getElementById('latest-grade-records');
if (gradeRecordsSection) {
  const body = document.getElementById('grade-records-body');
  const pagination = document.getElementById('grade-records-pagination');
  const status = document.getElementById('grade-records-status');
  let currentPage = Number(pagination.querySelector('[data-page].is-active')?.dataset.page || 1);
  let totalPages = Number(pagination.dataset.totalPages || 1);
  let activeRequest;

  function makeCell(row, value) {
    const cell = document.createElement('td');
    cell.textContent = value === null || value === undefined || value === '' ? '—' : String(value);
    row.appendChild(cell);
  }

  function updateRecords(records) {
    const fragment = document.createDocumentFragment();
    if (!records.length) {
      const row = document.createElement('tr');
      const cell = document.createElement('td');
      cell.colSpan = 6;
      cell.className = 'empty';
      cell.textContent = 'No grade records imported yet.';
      row.appendChild(cell);
      fragment.appendChild(row);
    } else {
      records.forEach(record => {
        const row = document.createElement('tr');
        makeCell(row, record.student_id);
        makeCell(row, record.subject_code);
        makeCell(row, record.status ? record.status.charAt(0).toUpperCase() + record.status.slice(1) : '');
        makeCell(row, record.grade);
        makeCell(row, record.term);
        makeCell(row, record.imported_at);
        fragment.appendChild(row);
      });
    }
    body.replaceChildren(fragment);
  }

  function updatePagination(page, pages, total) {
    currentPage = page;
    totalPages = pages;
    pagination.dataset.totalPages = String(pages);
    pagination.replaceChildren();
    pagination.hidden = total < 10;
    pagination.style.display = total < 10 ? 'none' : '';
    if (total < 10) return;

    const first = Math.floor((page - 1) / 10) * 10 + 1;
    const last = Math.min(first + 9, pages);
    const previous = document.createElement('button');
    previous.type = 'button';
    previous.className = 'pagination-button';
    previous.dataset.action = 'previous';
    previous.textContent = 'Previous';
    previous.disabled = page === 1;
    pagination.appendChild(previous);

    for (let number = first; number <= last; number++) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `pagination-button${number === page ? ' is-active' : ''}`;
      button.dataset.page = String(number);
      if (number === page) button.setAttribute('aria-current', 'page');
      button.textContent = String(number);
      pagination.appendChild(button);
    }

    const next = document.createElement('button');
    next.type = 'button';
    next.className = 'pagination-button';
    next.dataset.action = 'next';
    next.textContent = 'Next';
    next.disabled = page === pages;
    pagination.appendChild(next);
  }

  pagination.addEventListener('click', async event => {
    const target = event.target instanceof Element ? event.target : null;
    const button = target ? target.closest('button[data-page], button[data-action]') : null;
    if (!button || button.disabled) return;
    const requestedPage = button.dataset.page
      ? Number(button.dataset.page)
      : currentPage + (button.dataset.action === 'next' ? 1 : -1);
    if (!Number.isInteger(requestedPage) || requestedPage < 1 || requestedPage > totalPages) return;

    if (activeRequest) activeRequest.abort();
    activeRequest = new AbortController();
    const request = activeRequest;
    gradeRecordsSection.setAttribute('aria-busy', 'true');
    status.textContent = 'Loading grade records…';
    pagination.querySelectorAll('button').forEach(control => { control.disabled = true; });

    try {
      const endpoint = new URL(gradeRecordsSection.dataset.endpoint, window.location.origin);
      endpoint.searchParams.set('page', String(requestedPage));
      const response = await fetch(endpoint, {
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
        signal: request.signal
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || 'Unable to load grade records.');
      if (request !== activeRequest) return;
      updateRecords(payload.records);
      updatePagination(payload.page, payload.total_pages, payload.total_records);
      status.textContent = '';
    } catch (error) {
      if (error.name === 'AbortError') return;
      status.textContent = 'Unable to load grade records. Please try again.';
    } finally {
      if (request === activeRequest) {
        gradeRecordsSection.removeAttribute('aria-busy');
        pagination.querySelectorAll('button').forEach(control => { control.disabled = false; });
        const previous = pagination.querySelector('[data-action="previous"]');
        const next = pagination.querySelector('[data-action="next"]');
        if (previous) previous.disabled = currentPage === 1;
        if (next) next.disabled = currentPage === totalPages;
      }
    }
  });
}
