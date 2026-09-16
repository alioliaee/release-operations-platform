(() => {
  const sidebar = document.querySelector('#sidebar');
  document.querySelectorAll('[data-sidebar-toggle]').forEach(btn => btn.addEventListener('click', () => sidebar?.classList.toggle('open')));

  document.querySelectorAll('[data-file-input]').forEach(input => {
    input.addEventListener('change', () => {
      const label = input.closest('.drop-zone')?.querySelector('[data-file-name]');
      if (label) label.textContent = input.files?.[0]?.name || 'Choose file';
    });
  });

  document.querySelectorAll('[data-loading-form]').forEach(form => {
    form.addEventListener('submit', () => {
      const button = form.querySelector('button[type="submit"]');
      if (button) {
        button.disabled = true;
        button.dataset.original = button.innerHTML;
        button.innerHTML = '<span class="spinner"></span><span>Working…</span>';
      }
    });
  });

  document.querySelectorAll('[data-copy-target]').forEach(button => {
    button.addEventListener('click', async () => {
      const target = document.querySelector(button.dataset.copyTarget);
      if (!target) return;
      await navigator.clipboard.writeText(target.textContent || '');
      const original = button.textContent;
      button.textContent = 'Copied';
      setTimeout(() => button.textContent = original, 1200);
    });
  });

  document.querySelectorAll('[data-download-text]').forEach(button => {
    button.addEventListener('click', () => {
      const target = document.querySelector(button.dataset.downloadText);
      if (!target) return;
      const blob = new Blob([target.textContent || ''], { type: 'application/json;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = button.dataset.filename || 'output.txt';
      anchor.click();
      URL.revokeObjectURL(url);
    });
  });

  const projectSelect = document.querySelector('[data-project-select]');
  const environmentSelect = document.querySelector('[data-environment-select]');
  const profileData = document.querySelector('#profile-data');
  if (projectSelect && environmentSelect && profileData) {
    let profiles = {};
    try { profiles = JSON.parse(profileData.textContent || '{}'); } catch (_) { profiles = {}; }
    const populateEnvironments = () => {
      const selected = environmentSelect.dataset.selected || '';
      environmentSelect.innerHTML = '<option value="">Select environment</option>';
      Object.keys(profiles[projectSelect.value] || {}).forEach(name => {
        const option = document.createElement('option');
        option.value = name;
        option.textContent = name;
        option.selected = name === selected;
        environmentSelect.appendChild(option);
      });
      environmentSelect.dataset.selected = '';
    };
    projectSelect.addEventListener('change', populateEnvironments);
    populateEnvironments();
  }
})();
