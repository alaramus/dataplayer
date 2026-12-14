import { useMutation, useQuery, useQueryClient } from "@tanstack/vue-query"

import { InstallationService, UsersService } from "@/client"
import type { UserInvite, UserUpdate } from "@/client"
import { currentUserKey } from "@/shared/auth/currentUser"

/**
 * The accounts an administrator manages.
 *
 * Separate from the directory in `features/connectors/grants.ts`, which any
 * signed-in user reads to name a colleague. These routes are the superuser's
 * and answer 403 to anybody else — an administrator has rights over accounts
 * and none over data (D34), and this is the whole of the first half.
 */
export const usersKey = ["users", "all"] as const

export function useUsers() {
  return useQuery({
    queryKey: usersKey,
    queryFn: async () => (await UsersService.readUsers({ query: { limit: 1000 } })).data,
  })
}

export function useCreateUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: UserInvite) =>
      (await UsersService.createUser({ body })).data,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: usersKey }),
  })
}

/** A new link to choose a password; the previous one, and any password, stop working. */
export function useInviteUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (userId: string) =>
      (await UsersService.inviteUser({ path: { user_id: userId } })).data,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: usersKey }),
  })
}

export function useUpdateUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (payload: { userId: string; body: UserUpdate }) =>
      (
        await UsersService.updateUser({
          path: { user_id: payload.userId },
          body: payload.body,
        })
      ).data,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: usersKey }),
  })
}

/** The administrator's role to another account; the caller stays a superuser (D549). */
export function useHandOverAdministrator() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (userId: string) =>
      (await UsersService.handOverAdministrator({ path: { user_id: userId } })).data,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: usersKey })
      // The caller is no longer the administrator: the settings leave their screen.
      await queryClient.invalidateQueries({ queryKey: currentUserKey })
    },
  })
}

export function useDeleteUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (userId: string) =>
      (await UsersService.deleteUser({ path: { user_id: userId } })).data,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: usersKey }),
  })
}

/** The installation's settings (D548), the administrator's alone like accounts. */
export const settingsKey = ["installation", "settings"] as const

export function useInstallationSettings() {
  return useQuery({
    queryKey: settingsKey,
    queryFn: async () => (await InstallationService.readSettings()).data,
  })
}

/** Several settings saved together: all of them, or none when one is refused. */
export function useChangeSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (values: Record<string, number | string | boolean | null>) =>
      (await InstallationService.changeSettings({ body: { values } })).data,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: settingsKey }),
  })
}

/** What updating may be offered here (D553), the administrator's alone. */
export const updateKey = ["installation", "update"] as const

export function useUpdateState() {
  return useQuery({
    queryKey: updateKey,
    queryFn: async () => (await InstallationService.readUpdate()).data,
  })
}

/** Ask the release whether a newer version is there. Asked, not polled. */
export function useCheckUpdate() {
  return useMutation({
    mutationFn: async () => (await InstallationService.checkUpdate()).data,
  })
}

/** Write the update job down. The updater carries it out (D553). */
export function useStartUpdate() {
  return useMutation({
    mutationFn: async () => (await InstallationService.startUpdate()).data,
  })
}

export function useResetSetting() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (name: string) =>
      (await InstallationService.resetSetting({ path: { name } })).data,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: settingsKey }),
  })
}
