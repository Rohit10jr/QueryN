import { createFileRoute, Outlet } from '@tanstack/react-router';

export const Route = createFileRoute('/_sidebar-layout/_chat-layout')({
	component: Outlet,
});
