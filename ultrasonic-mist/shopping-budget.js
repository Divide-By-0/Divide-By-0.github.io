(() => {
  const fields = [...document.querySelectorAll('.mist-ledger input')];
  const total = document.getElementById('budget-total');
  const note = document.getElementById('budget-note');
  const currency = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});
  const key = 'mist-tree.receipts.v1';
  let saved = true;
  try {
    const amounts = JSON.parse(localStorage.getItem(key) || '{}');
    for (const field of fields) field.value = amounts[field.name] ?? '';
  } catch {
    saved = false;
  }

  function update(event) {
    const entered = fields.filter(field => field.value && field.validity.valid);
    const cents = entered.reduce((sum, field) => sum + Math.round(field.valueAsNumber * 100), 0);
    total.textContent = entered.length ? currency.format(cents / 100) + ' recorded' : '5 items bought · totals pending';
    if (event) {
      try {
        localStorage.setItem(key, JSON.stringify(Object.fromEntries(entered.map(field => [field.name, field.value]))));
        saved = true;
      } catch {
        saved = false;
      }
    }
    const message = saved ? 'Saved only in this browser.' : 'Storage unavailable. Amounts last until reload.';
    const pending = entered.some(field => field.name === 'splitter') ? '' : ' Splitter excluded until paid.';
    note.textContent = fields.some(field => !field.validity.valid)
      ? 'Use a positive amount or zero with up to two decimal places. Invalid entries are excluded.'
      : message + pending + ' Blank amounts are excluded.';
  }
  fields.forEach(field => field.addEventListener('input', update));
  update();
})();
