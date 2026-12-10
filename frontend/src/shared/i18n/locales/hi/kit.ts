/** कंपोनेंट किट के अपने शब्द: खाली अवस्थाएँ, कॉपी बटन, चयनकर्ता (shared/ui)। */
import type { Messages } from "../en"

export const kit: Messages["kit"] = {
  copy: {
    tooltip: "कॉपी करें",
  },
  color_picker: {
    reset: "रंग रीसेट करें",
  },
  file: {
    choose_one: "एक फ़ाइल चुनें",
    choose_many: "फ़ाइलें चुनें",
  },
  date_time: {
    pick: "दिन और समय चुनें, UTC में",
    pick_time: "समय चुनें, UTC में",
    pick_day: "दिन चुनें",
    pick_day_and_time: "दिन और समय चुनें",
    pick_time_of_day: "दिन का समय चुनें",
    local: "आपकी घड़ी से {time}",
  },
  fullscreen: {
    enter: "स्क्रीन भरें",
    leave: "फ़ुलस्क्रीन छोड़ें",
    unsupported: "यह ब्राउज़र स्क्रीन नहीं भर सकता",
  },
  layout: {
    user_menu: "उपयोगकर्ता मेन्यू",
    role_administrator: "व्यवस्थापक",
    role_superuser: "सुपरयूज़र",
    role_user: "उपयोगकर्ता",
    preferences: "प्राथमिकताएँ",
    admin: "एडमिन",
    sign_out: "साइन आउट करें",
    help_center: "सहायता केंद्र",
  },
  option: {
    clear: "साफ़ करें",
  },
  progress: {
    paused: "रुका हुआ",
  },
  table: {
    empty: "दिखाने के लिए कुछ नहीं",
  },
  tree: {
    tick: "{name} पर टिक लगाएँ",
  },
}
