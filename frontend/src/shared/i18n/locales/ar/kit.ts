/** كلمات مجموعة المكوّنات: الحالات الفارغة، أزرار النسخ، المنتقيات (shared/ui). */
import type { Messages } from "../en"

export const kit: Messages["kit"] = {
  copy: {
    tooltip: "نسخ",
  },
  color_picker: {
    reset: "إعادة تعيين اللون",
  },
  file: {
    choose_one: "اختيار ملف",
    choose_many: "اختيار ملفات",
  },
  date_time: {
    pick: "اختيار يوم ووقت، بتوقيت UTC",
    pick_time: "اختيار وقت، بتوقيت UTC",
    pick_day: "اختيار يوم",
    pick_day_and_time: "اختيار يوم ووقت",
    pick_time_of_day: "اختيار وقت من اليوم",
    local: "{time} بتوقيتك",
  },
  fullscreen: {
    enter: "ملء الشاشة",
    leave: "الخروج من ملء الشاشة",
    unsupported: "لا يستطيع هذا المتصفح ملء الشاشة",
  },
  layout: {
    user_menu: "قائمة المستخدم",
    role_administrator: "مسؤول",
    role_superuser: "مستخدم فائق",
    role_user: "مستخدم",
    preferences: "التفضيلات",
    admin: "الإدارة",
    sign_out: "تسجيل الخروج",
    help_center: "مركز المساعدة",
  },
  option: {
    clear: "مسح",
  },
  progress: {
    paused: "متوقف مؤقتًا",
  },
  table: {
    empty: "لا شيء للعرض",
  },
  tree: {
    tick: "تحديد {name}",
  },
}
