document.querySelector('[data-confirm]')?.form.addEventListener('submit', event => {
  if (!confirm('Подтвердить досрочное прекращение договора?')) event.preventDefault()
})
const room = document.querySelector('[name=premise_id]')
room?.addEventListener('change', () => {
  const rate = room.selectedOptions[0].textContent.split(' · ')[2]
  if (rate) room.form.elements.rate.value = rate.split(' ')[0]
})
