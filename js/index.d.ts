export declare const VERSION: string;
export declare const TOOL_NAME: "issue_refund";
export declare const TOOL_DESCRIPTION: string;
export declare const TOOL_PARAMETERS: Record<string, unknown>;

export declare class VetoLoomError extends Error {
  status?: number;
}

export type RefundStatus =
  | "completed" | "in_progress" | "waiting_for_approval" | "blocked" | "failed" | "resolved_with_store_credit" | string;

export interface ToolResult {
  refund_id?: string | null;
  status: RefundStatus | "not_done";
  reason: string;
  suggestion?: unknown;
  what_to_do: string;
}

export declare class Decision {
  id: string | null;
  status: RefundStatus;
  reason: string;
  suggestion: unknown;
  cents: number | null;
  currency: string | null;
  readonly raw: Record<string, unknown>;
  readonly refunded: boolean;
  readonly waiting: boolean;
  readonly blocked: boolean;
  readonly agentMessage: string;
  toToolResult(): ToolResult;
}

export interface RefundRequest {
  orderId: string;
  amount: string | number;
  instruction: string;
  customerMessage?: string;
  idempotencyKey?: string;
  waitMs?: number;
}

export declare function toCents(amount: string | number): number;

export declare class VetoLoom {
  constructor(options?: { agentKey?: string; baseUrl?: string; timeoutMs?: number; fetch?: typeof fetch });
  refund(request: RefundRequest): Promise<Decision>;
  get(refundId: string): Promise<Decision>;
  runTool(args: string | { order_id: string; amount: string; reason: string; customer_message?: string }): Promise<ToolResult>;
  tool(): { name: string; description: string; parameters: Record<string, unknown>; execute(args: unknown): Promise<ToolResult> };
  openaiChatTool(): { type: "function"; function: { name: string; description: string; parameters: Record<string, unknown> } };
  anthropicTool(): { name: string; description: string; input_schema: Record<string, unknown> };
  vercelTool<S>(jsonSchema: (schema: Record<string, unknown>) => S): { description: string; inputSchema: S; execute(args: unknown): Promise<ToolResult> };
}
