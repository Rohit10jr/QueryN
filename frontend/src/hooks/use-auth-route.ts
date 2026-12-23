// Unauthenticated entry route: always send users to /login. They can click
// "Sign up" from there if they don't have an account.
export function useAuthRoute(): string {
	return '/login';
}
