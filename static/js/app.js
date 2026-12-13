const search = document.getElementById('subjectSearch');
if (search) {
  search.addEventListener('input', () => {
    const query = search.value.toLowerCase();
    document.querySelectorAll('#subjectTable tbody tr').forEach(row => {
      row.hidden = !row.textContent.toLowerCase().includes(query);
    });
  });
}
