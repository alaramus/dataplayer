/** Die eigenen Wörter des Komponenten-Kits: leere Zustände, Kopierknöpfe, Auswahlfelder (shared/ui). */
import type { Messages } from "../en"

export const kit: Messages["kit"] = {
  copy: {
    tooltip: "Kopieren",
  },
  color_picker: {
    reset: "Farbe zurücksetzen",
  },
  file: {
    choose_one: "Eine Datei auswählen",
    choose_many: "Dateien auswählen",
  },
  date_time: {
    pick: "Tag und Uhrzeit in UTC auswählen",
    pick_time: "Uhrzeit in UTC auswählen",
    pick_day: "Einen Tag auswählen",
    pick_day_and_time: "Tag und Uhrzeit auswählen",
    pick_time_of_day: "Uhrzeit auswählen",
    local: "{time} nach Ihrer Uhr",
  },
  fullscreen: {
    enter: "Den Bildschirm füllen",
    leave: "Vollbild verlassen",
    unsupported: "Dieser Browser kann den Bildschirm nicht füllen",
  },
  layout: {
    user_menu: "Benutzermenü",
    role_administrator: "Administrator",
    role_superuser: "Superuser",
    role_user: "Benutzer",
    preferences: "Einstellungen",
    admin: "Verwaltung",
    sign_out: "Abmelden",
    help_center: "Hilfe-Center",
  },
  option: {
    clear: "Leeren",
  },
  progress: {
    paused: "Pausiert",
  },
  table: {
    empty: "Nichts anzuzeigen",
  },
  tree: {
    tick: "„{name}“ markieren",
  },
}
