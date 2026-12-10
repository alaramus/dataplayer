/** Las palabras propias del kit de componentes: estados vacíos, botones de copia, selectores (shared/ui). */
import type { Messages } from "../en"

export const kit: Messages["kit"] = {
  copy: {
    tooltip: "Copiar",
  },
  color_picker: {
    reset: "Restablecer el color",
  },
  file: {
    choose_one: "Elige un archivo",
    choose_many: "Elige archivos",
  },
  date_time: {
    pick: "Elige un día y una hora, en UTC",
    pick_time: "Elige una hora, en UTC",
    pick_day: "Elige un día",
    pick_day_and_time: "Elige un día y una hora",
    pick_time_of_day: "Elige una hora del día",
    local: "{time} en tu hora local",
  },
  fullscreen: {
    enter: "Pantalla completa",
    leave: "Salir de pantalla completa",
    unsupported: "Este navegador no puede usar la pantalla completa",
  },
  layout: {
    user_menu: "Menú de usuario",
    role_administrator: "Administrador",
    role_superuser: "Superusuario",
    role_user: "Usuario",
    preferences: "Preferencias",
    admin: "Administración",
    sign_out: "Cerrar sesión",
    help_center: "Centro de ayuda",
  },
  option: {
    clear: "Borrar",
  },
  progress: {
    paused: "En pausa",
  },
  table: {
    empty: "No hay nada que mostrar",
  },
  tree: {
    tick: "Marcar {name}",
  },
}
