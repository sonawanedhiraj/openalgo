async function refreshPaperStatus() {
 const status = document.getElementById('status')
 try {
 const response = await fetch('./status')
 if (!response.ok) throw new Error('Status unavailable')
 const s = await response.json()
 if (s.route !== document.body.dataset.route) {
   status.textContent = 'Execution mode changed. Reload before editing.'
   document.querySelectorAll('button').forEach(button => {button.disabled=true})
   return
 }
 status.textContent = [s.enabled ? 'Enabled' : 'Disabled',s.status,s.heartbeat || 'No heartbeat',s.count+' settled signals'].join(' · ')
 document.getElementById('quote').textContent = s.last_quote ? 'Last scanner tick · '+s.last_quote : 'No scanner tick received yet · Waiting for NSE data'
 document.getElementById('position').textContent = s.symbol ? s.symbol+' · '+(s.position ? 'Shares open: '+s.position.left+' · Entry: '+s.position.entry.toFixed(2) : 'Waiting for fills') : 'No pending trade'
 if (!s.history_ready) document.getElementById('quote').textContent += ' · Historify locked, waiting for warmup'
 const a=s.account
 const amounts=[a.cash+a.bank,a.cash,a.bank,a.size]
 document.querySelectorAll('.amount').forEach((node,i)=>{node.textContent=amounts[i].toLocaleString('en-IN',{style:'currency',currency:'INR'})})
 } catch {
 status.textContent = 'Connection lost. Reload to verify sandbox status.'
 }
}
refreshPaperStatus()
setInterval(refreshPaperStatus, 20000)
