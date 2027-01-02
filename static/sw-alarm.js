// Service worker notifikasi alarm Kotak Amal Cerdas (dipasang oleh dashboard pengurus, lihat notif_web.py).
// Tetap hidup walaupun dashboard diminimalkan atau browser ditutup. Saat server mengirim push, service worker
// membaca status alarm dari server.py lalu menampilkan notifikasi: berbunyi selama buzzer kotak berbunyi,
// senyap kalau kotak kembali aman, alarm dihentikan, atau buzzer sedang dimatikan dari dashboard.
const PARAM = new URL(self.location.href).searchParams;
const SERVER = PARAM.get("server") || "";
const DASHBOARD = PARAM.get("dashboard") || self.registration.scope;
const GETAR = { Diguncang: [150, 100, 150, 100, 150, 100, 150], Diangkat: [400, 300, 400, 300, 400], Terguling: [1500] };

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

async function bacaStatus() {
  try {
    const r = await fetch(SERVER + "/alarm/status", { cache: "no-store" });
    return r.ok ? await r.json() : null;
  } catch (e) {
    return null;
  }
}

function jam(iso) {
  const d = iso ? new Date(iso) : new Date();
  return String(d.getHours()).padStart(2, "0") + "." + String(d.getMinutes()).padStart(2, "0");
}

self.addEventListener("push", (event) => {
  event.waitUntil((async () => {
    const s = await bacaStatus();
    const dasar = { tag: "alarm-kotak-amal", renotify: true, data: { url: DASHBOARD }, lang: "id" };
    if (!s) {
      return self.registration.showNotification("Peringatan kotak amal", { ...dasar, requireInteraction: true,
        vibrate: GETAR.Diangkat, body: "Server mengirim peringatan. Buka dashboard pengurus untuk mengecek kotak." });
    }
    if (s.alarm && s.alarm !== "Normal") {
      const bisu = !!s.buzzer_mati;
      return self.registration.showNotification("Kotak amal " + s.alarm.toLowerCase() + "!", { ...dasar,
        requireInteraction: true, silent: bisu, vibrate: bisu ? undefined : GETAR[s.alarm],
        body: (bisu ? "Buzzer sedang dimatikan dari dashboard. " : "Buzzer kotak berbunyi sejak " + jam(s.sejak) + ". ")
              + "Segera cek kotak, lalu hentikan alarm di dashboard." });
    }
    const judul = s.kejadian === "dihentikan" ? "Alarm kotak amal dihentikan" : "Kotak amal kembali aman";
    return self.registration.showNotification(judul, { ...dasar, silent: true, renotify: false,
      body: (s.kejadian === "dihentikan" ? "Alarm dihentikan dari dashboard pukul " : "Sensor membaca gerakan normal lagi pukul ")
            + jam(s.waktu) + "." });
  })());
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(self.clients.openWindow(event.notification.data && event.notification.data.url || DASHBOARD));
});
