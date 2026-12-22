export const queryKeys = {
  status: ["status"] as const,
  kbs: ["kbs"] as const,
  documents: (kbId: string) => ["documents", kbId] as const,
  conversations: (kbId: string) => ["conversations", kbId] as const,
  messages: (conversationId: string) => ["messages", conversationId] as const,
};
