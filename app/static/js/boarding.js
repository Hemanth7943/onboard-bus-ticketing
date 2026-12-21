(() => {
  const root = document.getElementById('boarding-app');
  if (!root) return;
  const byId = (id) => document.getElementById(id);
  const errorBox = byId('boarding-error');
  let currentBus = null;
  let scanner = null;
  let pendingPayment = null;
  const showError = (message) => { errorBox.textContent = message; errorBox.classList.remove('d-none'); };
  const clearError = () => { errorBox.textContent = ''; errorBox.classList.add('d-none'); };
  async function jsonRequest(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(data.message || 'The request could not be completed.');
      error.status = response.status;
      error.code = data.error;
      throw error;
    }
    return data;
  }
  function showSignInRequired() {
    errorBox.replaceChildren(document.createTextNode('Sign in with a passenger account to continue checkout and save your ticket. '));
    [['Sign in', root.dataset.loginUrl], ['Create account', root.dataset.registerUrl]].forEach(([label, href], index) => {
      if (index) errorBox.append(document.createTextNode(' · '));
      const link = document.createElement('a'); link.href = href; link.textContent = label; link.className = 'alert-link';
      errorBox.append(link);
    });
    errorBox.classList.remove('d-none');
  }
  async function displayBus(data) {
    currentBus = data;
    byId('journey').classList.remove('d-none');
    byId('bus-heading').textContent = `Bus ${data.bus.number} (${data.bus.registration})`;
    byId('route-heading').textContent = data.route ? `${data.route.code} · ${data.route.name} · ${data.route.origin} → ${data.route.destination}` : 'No assigned route';
    const list = byId('stops-list'); list.replaceChildren();
    const selects = [byId('source-stop'), byId('destination-stop')];
    selects.forEach((select) => select.replaceChildren(new Option('Choose a stop', '')));
    data.stops.forEach((stop) => {
      const li = document.createElement('li'); li.textContent = stop.name; list.append(li);
      selects.forEach((select) => select.add(new Option(`${stop.sequence}. ${stop.name}`, stop.id)));
    });
  }
  async function resolveToken(token) {
    clearError();
    try { const data = await jsonRequest(`/api/v1/bus-qr/${encodeURIComponent(token)}`); await displayBus(data); }
    catch (error) { showError(error.message || 'This QR code is invalid or unknown.'); }
  }
  async function loadBuses() {
    try { const data = await jsonRequest('/api/v1/buses'); data.buses.forEach((bus) => byId('manual-bus').add(new Option(`${bus.number} — ${bus.registration}`, bus.number))); }
    catch (_) { byId('scan-status').textContent = 'Bus list unavailable; scan a valid bus QR code.'; }
  }
  byId('select-bus').addEventListener('click', async () => {
    clearError(); const number = byId('manual-bus').value;
    if (!number) return showError('Choose a bus or scan its QR code.');
    try { await displayBus(await jsonRequest('/api/v1/bus-selection', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({bus_number:number})})); }
    catch (error) { showError(error.message); }
  });
  byId('validate-journey').addEventListener('click', async () => {
    byId('journey-status').textContent = '';
    byId('fare-review').classList.add('d-none');
    byId('payment-result').classList.add('d-none');
    if (!currentBus) return showError('Select an active bus first.');
    try {
      const passengerCount = byId('passenger-count').value;
      const quote = await jsonRequest('/api/v1/fare/quote', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({bus_number:currentBus.bus.number, source_stop_id:byId('source-stop').value, destination_stop_id:byId('destination-stop').value, passenger_count:passengerCount})});
      byId('quote-route').textContent = `${quote.route_code} · ${quote.route_name}`;
      byId('quote-source').textContent = quote.source_stop;
      byId('quote-destination').textContent = quote.destination_stop;
      byId('quote-count').textContent = quote.passenger_count;
      byId('quote-person-fare').textContent = `₹${quote.fare_per_passenger_rupees} INR`;
      byId('quote-amount').textContent = `₹${quote.amount_rupees} ${quote.currency}`;
      byId('quote-label').textContent = quote.fare_label;
      byId('fare-review').classList.remove('d-none');
    } catch (error) { byId('journey-status').textContent = ''; showError(error.message); }
  });
  [byId('source-stop'), byId('destination-stop'), byId('passenger-count')].forEach((select) => select.addEventListener('change', () => byId('fare-review').classList.add('d-none')));
  function showPaymentResult(data) {
    byId('payment-result').classList.remove('d-none');
    byId('payment-methods').classList.add('d-none');
    byId('simulation-actions').classList.add('d-none');
    byId('payment-message').textContent = data.payment_status === 'paid'
      ? `Payment verified; ticket ${data.ticket_number} is ${data.ticket_status}. View it from My Tickets.`
      : `Payment ${data.payment_status}. No valid ticket has been issued.`;
    if (data.payment_status === 'paid' && data.simulated) byId('payment-message').textContent += ' SIMULATED — no money was collected.';
    if (data.payment_status === 'paid' && data.booking_reference) {
      const link = document.createElement('a'); link.href = `/passenger/bookings/${encodeURIComponent(data.booking_reference)}`;
      link.className = 'btn btn-primary mt-2'; link.textContent = `Open ${data.passenger_count || 1} digital ticket${(data.passenger_count || 1) === 1 ? '' : 's'}`;
      byId('payment-result').append(link);
    }
  }
  async function loadRazorpay() {
    if (window.Razorpay) return;
    await new Promise((resolve, reject) => {
      const script = document.createElement('script'); script.src = 'https://checkout.razorpay.com/v1/checkout.js';
      script.onload = resolve; script.onerror = () => reject(new Error('Razorpay checkout could not be loaded.'));
      document.head.append(script);
    });
  }
  byId('create-payment').addEventListener('click', async () => {
    clearError(); byId('payment-result').classList.add('d-none');
    byId('create-payment').disabled = true;
    try {
      pendingPayment = await jsonRequest('/api/v1/payments', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({bus_number:currentBus.bus.number, source_stop_id:byId('source-stop').value, destination_stop_id:byId('destination-stop').value, passenger_count:byId('passenger-count').value})});
      byId('payment-result').classList.remove('d-none');
      byId('payment-message').textContent = pendingPayment.simulation_notice || 'Razorpay TEST MODE checkout. No live credentials are used.';
      if (pendingPayment.checkout_mode === 'simulated') {
        byId('payment-methods').classList.remove('d-none');
        return;
      }
      await loadRazorpay();
      const checkout = new Razorpay({key:pendingPayment.razorpay_key_id, order_id:pendingPayment.provider_order_id,
        amount:pendingPayment.amount_paise, currency:'INR', name:'BMTC 401M Demo Ticket',
        description:'Razorpay TEST MODE payment',
        handler:async (proof) => {
          byId('payment-message').textContent = 'Verifying payment with the server…';
          try { showPaymentResult(await jsonRequest('/api/v1/payments/verify', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({payment_reference:pendingPayment.payment_reference, razorpay_order_id:proof.razorpay_order_id, razorpay_payment_id:proof.razorpay_payment_id, razorpay_signature:proof.razorpay_signature})})); }
          catch (error) { byId('payment-message').textContent = `${error.message} Ticket remains unpaid until provider verification succeeds.`; }
        },
        modal:{ondismiss:async () => { try { showPaymentResult(await jsonRequest(`/api/v1/payments/${pendingPayment.payment_reference}/cancel`, {method:'POST'})); } catch (_) {} }}
      });
      checkout.on('payment.failed', async (event) => {
        try { showPaymentResult(await jsonRequest(`/api/v1/payments/${pendingPayment.payment_reference}/failure`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({reason:event.error && event.error.description})})); }
        catch (_) { byId('payment-message').textContent = 'Payment failed. The ticket remains unpaid.'; }
      });
      checkout.open();
    } catch (error) {
      if (error.status === 401 || error.code === 'authentication_required') showSignInRequired();
      else showError(error.message);
    } finally { byId('create-payment').disabled = false; }
  });
  byId('confirm-demo-payment').addEventListener('click', async () => {
    clearError();
    if (!pendingPayment) return showError('Start checkout before choosing a payment method.');
    const method = document.querySelector('input[name="demo-payment-method"]:checked')?.value;
    const button = byId('confirm-demo-payment'); button.disabled = true;
    byId('payment-message').textContent = 'Recording the demo payment and issuing your ticket…';
    try {
      const result = await jsonRequest(`/api/v1/payments/${pendingPayment.payment_reference}/simulate`, {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({outcome:'success', payment_method:method})
      });
      showPaymentResult(result);
    } catch (error) {
      if (error.status === 401 || error.status === 403) showSignInRequired();
      else showError(error.message);
      byId('payment-message').textContent = 'Payment was not completed. No ticket has been issued.';
    } finally { button.disabled = false; }
  });
  byId('simulation-actions').addEventListener('click', async (event) => {
    const button = event.target.closest('[data-outcome]');
    if (!button || !pendingPayment) return;
    try {
      const result = await jsonRequest(`/api/v1/payments/${pendingPayment.payment_reference}/simulate`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({outcome:button.dataset.outcome})});
      showPaymentResult(result);
    } catch (error) { showError(error.message); }
  });
  byId('start-scan').addEventListener('click', async () => {
    clearError();
    if (!window.Html5Qrcode) { byId('scan-status').textContent = 'QR scanner library unavailable. Use manual selection below.'; return; }
    try {
      scanner = new Html5Qrcode('reader');
      await scanner.start({facingMode:'environment'}, {fps:10, qrbox:{width:240,height:240}}, async (text) => {
        try { await scanner.stop(); } catch (_) {} byId('stop-scan').classList.add('d-none');
        try { const parsed = new URL(text, window.location.origin); const match = parsed.pathname.match(/\/board\/([A-Za-z0-9_-]+)/); const token = match ? match[1] : (parsed.searchParams.get('token') || (text.startsWith('BUSQR:') ? text.slice(6) : '')); if (!token) throw new Error('This QR code is invalid or unknown.'); await resolveToken(token); }
        catch (error) { showError(error.message || 'This QR code is invalid or unknown.'); }
      }, () => {});
      byId('stop-scan').classList.remove('d-none'); byId('scan-status').textContent = 'Camera ready. Point it at the bus QR code.';
    } catch (_) { byId('scan-status').textContent = 'Camera permission or device unavailable. Choose a bus manually below.'; }
  });
  byId('stop-scan').addEventListener('click', async () => { if (scanner) { try { await scanner.stop(); } catch (_) {} } byId('stop-scan').classList.add('d-none'); });
  loadBuses();
  if (root.dataset.token) resolveToken(root.dataset.token);
})();
