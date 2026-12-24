import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import type { ProfileNames } from "@/components/settings/edit-profile-dialog";
import { EditProfileDialog } from "@/components/settings/edit-profile-dialog";
import { signOut, updateProfile, useSession } from "@/lib/auth-client";
import { useAuthRoute } from "@/hooks/use-auth-route";
import { UserProfileCard } from "@/components/settings/profile-card";
import { useLocalStorage } from "@/hooks/use-local-storage";
import { soundNotificationStorage } from "@/hooks/use-stream-end-sound";
import { ThemeSelector } from "@/components/settings/theme-selector";
import { ChangePasswordDialog } from "@/components/settings/change-password-dialog";
import { DangerZone } from "@/components/settings/danger-zone";
import { Button } from "@/components/ui/button";
import {
  SettingsCard,
  SettingsPageWrapper,
} from "@/components/ui/settings-card";
import {
  SettingsControlRow,
  SettingsToggleRow,
} from "@/components/ui/settings-toggle-row";

export const Route = createFileRoute("/_sidebar-layout/settings/account")({
  component: GeneralPage,
});

function GeneralPage() {
  const navigate = useNavigate();
  const { data: session, refetch } = useSession();
  const user = session?.user;
  const queryClient = useQueryClient();
  const [soundEnabled, setSoundEnabled] = useLocalStorage(
    soundNotificationStorage,
  );

  const navigation = useAuthRoute();

  const [editOpen, setEditOpen] = useState(false);
  const [changePasswordOpen, setChangePasswordOpen] = useState(false);

  const editProfile: ProfileNames | null =
    user && editOpen
      ? { firstName: user.firstName, lastName: user.lastName }
      : null;

  // Updates the caller's own profile via PUT /api/update-profile/.
  const handleEdit = async (data: ProfileNames) => {
    await updateProfile({ firstName: data.firstName, lastName: data.lastName });
    await queryClient.invalidateQueries({ queryKey: ["session"] });
    await refetch();
  };

  const handleSignOut = async () => {
    queryClient.clear();
    await signOut({
      fetchOptions: {
        onSuccess: () => {
          navigate({ to: navigation });
        },
      },
    });
  };

  return (
    <SettingsPageWrapper>
      <UserProfileCard
        name={user?.name}
        email={user?.email}
        onEdit={() => setEditOpen(true)}
        onSignOut={handleSignOut}
      />

      <EditProfileDialog
        open={editOpen}
        onOpenChange={setEditOpen}
        profile={editProfile}
        onSubmit={handleEdit}
      />

      <SettingsCard title="General Settings" divide>
        {/* Sound notification — commented out; revisit once we wire the audio
            asset + permission flow. Uncomment to restore.
        <SettingsToggleRow
          id="sound-notification"
          label="Sound notification"
          description="Play a sound when the agent finishes responding."
          checked={soundEnabled}
          onCheckedChange={setSoundEnabled}
        />
        */}
        <SettingsControlRow
          label="Theme"
          description="Choose how Queryn looks."
          control={<ThemeSelector />}
        />
      </SettingsCard>

      <SettingsCard title="Security" divide>
        <SettingsControlRow
          label="Password"
          description="Change the password used to sign in to your account."
          control={
            <Button
              variant="outline"
              size="sm"
              onClick={() => setChangePasswordOpen(true)}
            >
              Change password
            </Button>
          }
        />
      </SettingsCard>

      <ChangePasswordDialog
        open={changePasswordOpen}
        onOpenChange={setChangePasswordOpen}
      />

      <DangerZone />

    </SettingsPageWrapper>
  );
}
