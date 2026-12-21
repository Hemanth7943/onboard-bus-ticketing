(() => {
  const cards = [...document.querySelectorAll('.ticket-live-status')];
  if (!cards.length) return;

  const dateLabel = (value) => {
    if (!value) return '';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? '' : date.toLocaleString();
  };

  async function refresh(card) {
    const locationMessage = card.querySelector('.ticket-location-message');
    const expiryMessage = card.querySelector('.ticket-expiry-message');
    const gpsPill = card.querySelector('.gps-state-pill');
    const gpsLabel = card.querySelector('.gps-state-label');
    const ticketCard = card.closest('.transit-ticket');
    try {
      const [ticketResponse, locationResponse] = await Promise.all([
        fetch(card.dataset.ticketStatusUrl, {headers: {Accept: 'application/json'}}),
        fetch(card.dataset.busLocationUrl, {headers: {Accept: 'application/json'}})
      ]);
      const ticket = ticketResponse.ok ? await ticketResponse.json() : null;
      const bus = locationResponse.ok ? await locationResponse.json() : null;

      if (bus) {
        const location = bus.location;
        if (!location) {
          gpsPill.dataset.gpsState = 'waiting';
          gpsLabel.textContent = bus.mode === 'LIVE' ? 'GPS waiting' : 'Demo waiting';
          locationMessage.textContent = bus.mode === 'LIVE'
            ? 'Live GPS is enabled; waiting for the bus device to send its first location.'
            : 'Demo tracking is enabled; no bus stop update has been recorded yet.';
        } else {
          const isLive = bus.mode === 'LIVE' && bus.location_status === 'available';
          gpsPill.dataset.gpsState = bus.location_status === 'stale' ? 'stale' : (isLive ? 'live' : 'demo');
          gpsLabel.textContent = bus.location_status === 'stale' ? 'GPS stale' : (isLive ? 'LIVE GPS' : 'SIMULATED');
          const at = location.stop_name ? `Last detected at ${location.stop_name}`
            : location.latitude != null && location.longitude != null
              ? `Last GPS position: ${Number(location.latitude).toFixed(5)}, ${Number(location.longitude).toFixed(5)}`
              : 'Last bus location received';
          locationMessage.textContent = `${bus.mode === 'LIVE' ? 'Live bus' : 'Demo bus'} · ${bus.location_status === 'stale' ? 'stale update' : at} · ${dateLabel(location.timestamp)}`;
        }
      } else {
        gpsPill.dataset.gpsState = 'unavailable';
        gpsLabel.textContent = 'GPS unavailable';
        locationMessage.textContent = 'Bus location is temporarily unavailable.';
      }

      if (!ticket) {
        expiryMessage.textContent = 'Ticket validity could not be refreshed.';
        return;
      }
      const badge = ticketCard && ticketCard.querySelector('.ticket-status');
      if (badge) {
        badge.textContent = ticket.ticket_status;
        badge.classList.toggle('valid', ticket.ticket_status === 'VALID');
        badge.classList.toggle('expired', ticket.ticket_status === 'EXPIRED');
        badge.classList.toggle('text-bg-success', ticket.ticket_status === 'VALID');
        badge.classList.toggle('text-bg-danger', ticket.ticket_status === 'EXPIRED');
      }
      const qr = ticketCard && ticketCard.querySelector('.ticket-qr');
      if (qr && ticket.ticket_status === 'EXPIRED') qr.hidden = true;

      if (ticket.ticket_status === 'EXPIRED') {
        expiryMessage.textContent = 'Ticket expired after the destination arrival grace period.';
        return;
      }
      if (ticket.expires_at && ticket.remaining_seconds != null) {
        const seconds = ticket.remaining_seconds;
        const left = `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, '0')}s`;
        expiryMessage.textContent = `Destination arrival confirmed · ticket expires in ${left} (${dateLabel(ticket.expires_at)}).`;
      } else {
        expiryMessage.textContent = `Ticket is valid. The ${ticket.grace_minutes}-minute expiry grace starts when the bus is detected at your destination.`;
      }
    } catch (_) {
      locationMessage.textContent = 'Tracking update unavailable; retrying shortly.';
    }
  }

  cards.forEach((card) => {
    refresh(card);
    window.setInterval(() => refresh(card), 15000);
  });
})();
