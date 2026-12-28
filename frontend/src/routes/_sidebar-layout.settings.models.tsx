import { createFileRoute } from '@tanstack/react-router';
import { SettingsModels } from '@/components/settings/models';
import { SettingsPageWrapper } from '@/components/ui/settings-card';

export const Route = createFileRoute('/_sidebar-layout/settings/models')({
	component: ModelsPage,
});

function ModelsPage() {
	return (
		<SettingsPageWrapper>
			<SettingsModels />
		</SettingsPageWrapper>
	);
}
