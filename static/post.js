const form = document.querySelector('form')
const output = document.querySelector('output')
const submit = form.querySelector('[value=publish]')
const selected = () => [...form.querySelectorAll(':checked')].filter(el=>el.name==='network')
function update(){
  const channels = selected()
  const names = channels.map(el=>el.value)
  document.querySelector('#yt').hidden = !names.includes('YouTube')
  document.querySelector('#tt').hidden = !names.includes('TikTok')
  submit.disabled = !channels.length || channels.some(el=>el.dataset.ready!=='1')
  output.textContent = submit.disabled ? '一括投稿には、選択した投稿先の接続設定が必要です。' : ''
}
form.onchange = update
update()
const video = form.querySelector('video')
form.elements.video.onchange = e=>{
  const file = e.target.files[0]
  if(video.src) URL.revokeObjectURL(video.src)
  video.hidden = !file
  video.nextElementSibling.hidden = !!file
  document.querySelector('#filename').textContent = file ? file.name + ' ・ クリックで変更' : ''
  if(file) video.src = URL.createObjectURL(file)
}
document.querySelector('#filename').onclick = ()=>form.elements.video.click()
form.onsubmit = async e=>{
  e.preventDefault()
  const data = new FormData(form)
  const action = e.submitter.value
  data.set('action', action)
  if(action==='publish' && !confirm(data.getAll('network').join('、')+' に送信します。XとInstagramは即時投稿されます。よろしいですか？')) return
  form.inert = true
  output.textContent = '処理中です。画面を閉じずにお待ちください。'
  try {
    const response = await fetch('/',{method:'POST',body:data})
    if(response.redirected) {
      location.replace('/?sent='+Date.now()+'#history')
      return
    }
    output.textContent = response.status===413 ? '動画は100MB以内にしてください' :
      [200,400,409].includes(response.status) ? await response.text() : '画面を再読み込みして履歴と接続設定を確認してください。'
  } catch {
    output.textContent = '通信が切れました。再送前に履歴と各SNSを確認してください。'
  }
  form.inert = false
}
