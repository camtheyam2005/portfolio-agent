/* Preserve Material search behind the quieter custom header control. */
document.querySelectorAll('[data-search-open]').forEach((button) => {
  button.addEventListener('click', () => {
    const toggle = document.getElementById('__search');
    if (toggle) {
      toggle.checked = true;
      toggle.dispatchEvent(new Event('change', { bubbles: true }));
      document.querySelector('.md-search__input')?.focus();
    }
  });
});
