import { useState, useEffect } from 'react';
import { useForm } from '@tanstack/react-form';

import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';

export interface ProfileNames {
	firstName?: string;
	lastName?: string;
}

interface EditProfileDialogProps {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	profile: ProfileNames | null;
	onSubmit: (data: ProfileNames) => Promise<void>;
}

export function EditProfileDialog({ open, onOpenChange, profile, onSubmit }: EditProfileDialogProps) {
	const [error, setError] = useState('');

	const form = useForm({
		defaultValues: {
			firstName: profile?.firstName ?? '',
			lastName: profile?.lastName ?? '',
		},
		onSubmit: async ({ value }) => {
			if (!profile) {
				return;
			}
			setError('');
			try {
				await onSubmit({ firstName: value.firstName, lastName: value.lastName });
				onOpenChange(false);
			} catch (err) {
				setError(err instanceof Error ? err.message : String(err));
			}
		},
	});

	useEffect(() => {
		if (open && profile) {
			form.reset();
			form.setFieldValue('firstName', profile.firstName ?? '');
			form.setFieldValue('lastName', profile.lastName ?? '');
		}
	}, [open, profile, form]);

	return (
		<Dialog open={open} onOpenChange={onOpenChange}>
			<DialogContent>
				<DialogHeader>
					<DialogTitle>Edit Profile</DialogTitle>
				</DialogHeader>
				<form
					onSubmit={(e) => {
						e.preventDefault();
						e.stopPropagation();
						form.handleSubmit();
					}}
					className='flex flex-col gap-4'
				>
					<div className='flex gap-3'>
						<form.Field name='firstName'>
							{(field) => (
								<div className='flex flex-col gap-2 flex-1'>
									<label htmlFor='edit-profile-firstname' className='text-sm font-medium'>
										First name
									</label>
									<Input
										id='edit-profile-firstname'
										type='text'
										placeholder='First name'
										value={field.state.value}
										onChange={(e) => field.handleChange(e.target.value)}
									/>
								</div>
							)}
						</form.Field>

						<form.Field name='lastName'>
							{(field) => (
								<div className='flex flex-col gap-2 flex-1'>
									<label htmlFor='edit-profile-lastname' className='text-sm font-medium'>
										Last name
									</label>
									<Input
										id='edit-profile-lastname'
										type='text'
										placeholder='Last name'
										value={field.state.value}
										onChange={(e) => field.handleChange(e.target.value)}
									/>
								</div>
							)}
						</form.Field>
					</div>

					{error && <p className='text-red-500 text-center text-sm'>{error}</p>}
					<div className='flex justify-end'>
						<Button type='submit'>Save changes</Button>
					</div>
				</form>
			</DialogContent>
		</Dialog>
	);
}
