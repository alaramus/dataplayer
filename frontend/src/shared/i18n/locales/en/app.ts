/** Words that belong to no one screen: sign-in, the language, the themes. */
export const common = {
  back_to_workspace: "Back to workspace",
}

export const language = {
  label: "Language",
  browser: "The browser's language",
  browser_hint: "Whatever language this browser asks for, or English",
}

export const auth = {
  sign_in: "Sign in",
  email: "Email",
  password: "Password",
  email_required: "Email is required",
  password_required: "Password is required",
  checking_server: "Checking server…",
  retry_connection: "Retry connection",
  sign_in_failed: "Could not sign in. Check the email and password.",
  welcome_tagline: "One place for every data source you work with",
  set_password: {
    title: "Choose your password",
    for_whom: "For {email}",
    new: "New password",
    repeat: "Repeat the password",
    too_short: "At least {n} character | At least {n} characters",
    mismatch: "The two passwords differ",
    submit: "Set password",
    done: "Password set. Sign in with it.",
    checking: "Checking the link…",
    invalid: "This link no longer works: it was used, it expired, or a newer one was issued. Ask your administrator for a new one.",
    to_sign_in: "Go to sign in",
  },
  first_admin: {
    title: "Set up DataPlayer",
    intro: "Nobody has an account here yet. Enter the setup code the server wrote to its log to become the administrator. This shows it:",
    code: "Setup code",
    code_required: "Enter the setup code from the server's log",
    name: "Your name (optional)",
    submit: "Become administrator",
    taken: "This installation already has an administrator.",
    failed: "Could not set up the administrator.",
  },
}

export const theme = {
  label: "Theme",
  light: "Light",
  paper_light: "Paper light",
  paper_light_hint: "Warm light paper with a bronze accent",
  classic: "Classic",
  classic_hint: "Blue chrome on white",
  dark: "Dark",
  paper: "Paper dark",
  paper_hint: "Warm dark paper with a bronze accent",
  midnight: "Midnight",
  midnight_hint: "The dimmest: near-black navy with an ice-blue accent",
  dark_blue: "Dark blue",
  dark_blue_hint: "Saturated navy with a cyan accent",
  dark_purple: "Dark purple",
  dark_purple_hint: "Purple neon with pink and cyan accents",
  system: "System",
  system_hint: "Light or Dark, as the operating system changes",
  switch_to: "Switch to {theme}",
}
