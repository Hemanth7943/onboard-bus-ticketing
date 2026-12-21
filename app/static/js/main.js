/**
 * Main client-side script for On-Board Digital Bus Ticketing System
 * BMTC 401M College Prototype
 */

document.addEventListener("DOMContentLoaded", () => {
    // Auto-dismiss alert banners after 5 seconds
    const alerts = document.querySelectorAll(".alert.alert-dismissible");
    alerts.forEach((alert) => {
        setTimeout(() => {
            const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
            if (bsAlert) {
                bsAlert.close();
            }
        }, 5000);
    });

    // Console greeting identifying prototype mode
    console.info(
        "%c[BMTC 401M]%c On-Board Digital Bus Ticketing System (College Prototype Initialized)",
        "background: #0b2545; color: #ffb703; font-weight: bold; padding: 2px 6px; border-radius: 3px;",
        "color: #134074; font-weight: normal;"
    );
});
