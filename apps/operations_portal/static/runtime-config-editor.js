(() => {
  const editor = document.querySelector('[data-runtime-editor]');
  if (!editor) return;

  const status = document.querySelector('[data-json-status]');
  const error = document.querySelector('[data-json-error]');
  const dirty = document.querySelector('[data-dirty-state]');
  const search = document.querySelector('[data-json-search]');
  const searchCount = document.querySelector('[data-search-count]');
  const formatButton = document.querySelector('[data-json-format]');
  const resetButton = document.querySelector('[data-json-reset]');
  const previewButton = document.querySelector('[data-preview-button]');
  const baseline = editor.dataset.baseline || editor.value;
  let isDirty = editor.value !== baseline;

  const setDirty = value => {
    isDirty = value;
    if (dirty) {
      dirty.textContent = value ? 'تغییر ذخیره‌نشده' : 'بدون تغییر';
      dirty.classList.toggle('is-dirty', value);
    }
  };

  const validate = () => {
    try {
      const parsed = JSON.parse(editor.value);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') {
        throw new Error('ریشه کانفیگ باید یک JSON Object باشد.');
      }
      status?.classList.remove('invalid');
      status?.classList.add('valid');
      if (status) status.textContent = 'JSON معتبر';
      if (error) error.textContent = '';
      if (previewButton) previewButton.disabled = false;
      return parsed;
    } catch (exc) {
      status?.classList.remove('valid');
      status?.classList.add('invalid');
      if (status) status.textContent = 'JSON نامعتبر';
      if (error) error.textContent = exc instanceof Error ? exc.message : String(exc);
      if (previewButton) previewButton.disabled = true;
      return null;
    }
  };

  const updateSearch = () => {
    if (!search || !searchCount) return;
    const needle = search.value.trim().toLocaleLowerCase();
    if (!needle) {
      searchCount.textContent = '';
      return;
    }
    const haystack = editor.value.toLocaleLowerCase();
    let count = 0;
    let index = 0;
    while ((index = haystack.indexOf(needle, index)) !== -1) {
      count += 1;
      index += Math.max(needle.length, 1);
    }
    searchCount.textContent = `${count} تطابق`;
  };

  editor.addEventListener('input', () => {
    setDirty(editor.value !== baseline);
    validate();
    updateSearch();
  });

  formatButton?.addEventListener('click', () => {
    const parsed = validate();
    if (!parsed) return;
    editor.value = JSON.stringify(parsed, null, 2);
    setDirty(editor.value !== baseline);
    updateSearch();
  });

  resetButton?.addEventListener('click', () => {
    if (editor.value === baseline || window.confirm('تغییرات ویرایشگر پاک شود و نسخه دریافت‌شده از Provider برگردد؟')) {
      editor.value = baseline;
      setDirty(false);
      validate();
      updateSearch();
    }
  });

  search?.addEventListener('input', updateSearch);

  editor.closest('form')?.addEventListener('submit', event => {
    if (!validate()) {
      event.preventDefault();
      editor.focus();
    }
  });

  window.addEventListener('beforeunload', event => {
    if (!isDirty) return;
    event.preventDefault();
    event.returnValue = '';
  });

  validate();
  setDirty(isDirty);
  updateSearch();
})();
