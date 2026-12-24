import type { UseChatHelpers } from '@ai-sdk/react';
import type { UIMessage, UIMessagePart } from '@/types/chat-types';

/** The ID used for new chats not yet persisted to the db. */
export const NEW_CHAT_ID = 'new-chat';

export const checkIsAgentRunning = (agent: Pick<UseChatHelpers<UIMessage>, 'status'>) => {
	return agent.status === 'streaming' || agent.status === 'submitted';
};

/** Extracts base64 image data from file parts in a message for the upload payload. */
export const extractImagesFromMessage = (message: UIMessage): { mediaType: string; data: string }[] => {
	return message.parts
		.filter((part): part is Extract<UIMessagePart, { type: 'file' }> => part.type === 'file')
		.filter((part) => part.mediaType.startsWith('image/') && part.url.startsWith('data:'))
		.map((part) => {
			const commaIdx = part.url.indexOf(',');
			return {
				mediaType: part.mediaType,
				data: commaIdx >= 0 ? part.url.slice(commaIdx + 1) : part.url,
			};
		});
};

export const getLastUserMessageIdx = (messages: UIMessage[]): number | undefined => {
	for (let i = messages.length - 1; i >= 0; i--) {
		if (messages[i].role === 'user') {
			return i;
		}
	}
	return undefined;
};

export const getTextFromUserMessageOrThrow = (message: UIMessage): string => {
	if (message.role !== 'user') {
		throw new Error('Message is not a user message.');
	}
	const textPart = message.parts.find((part) => part.type === 'text');
	if (!textPart) {
		return '';
	}
	return textPart.text;
};

export function parseBudgetError(error: Error | undefined): string | null {
	if (!error) {
		return null;
	}
	try {
		const parsed = JSON.parse(error.message);
		return parsed.code === 'BUDGET_EXCEEDED' ? (parsed.error ?? parsed.message ?? error.message) : null;
	} catch {
		return null;
	}
}
