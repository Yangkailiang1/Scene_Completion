export type Channel = "E" | "G" | "GT";
export type SourceRef = {
  document_id: string;
  start_line: number;
  end_line: number;
  quote: string;
  kind?: string;
  json_pointer?: string;
  origin?:
    | string
    | {
        document?: string | null;
        start_line?: number | null;
        end_line?: number | null;
        quote?: string;
        match: string;
        reason?: string;
        sheet?: string;
        cell_range?: string;
      };
};
export type SourceDocument = {
  id: string;
  name: string;
  role: string;
  content: string;
  hash?: string;
};
export type Party = {
  id: string;
  name: string;
  type: string;
  technology?: string;
  external?: boolean;
  original_refs?: SourceRef[];
};
export type Field = {
  id: string;
  name: string;
  location?: string;
  type?: string;
  required?: boolean | null;
  command_id?: string;
  call_step_id?: string;
  validation_step_ids?: string[];
  response_step_ids?: string[];
  rule_texts?: string[];
  conflicts?: string[];
  constraints: { kind: string; value: any; source_refs?: SourceRef[] }[];
  source_refs: SourceRef[];
};
export function fieldLabel(field: Field) {
  return field.location
    ? `${field.location}.${field.name}`
    : [field.command_id, field.name].filter(Boolean).join(" · ");
}
export type Step = {
  id: string;
  order: number;
  kind: string;
  layer: string;
  direction: string;
  sender: Party;
  receiver: Party;
  operation: {
    name: string;
    kinds: string[];
    kinds_source?: string;
    command_id?: string;
    command_ids?: string[];
    http_method?: string;
    http_path?: string;
    reason?: string;
  };
  data: Field[];
  api_id: string | null;
  entity_ids: string[];
  source_refs: SourceRef[];
  parent_id?: string | null;
  [key: string]: any;
};
export type Observation = {
  rr_records?: {
    id: string;
    trigger: string;
    concern_label?: string;
    concern_ids?: string[];
    expected_result: string | null;
    source_refs: {
      source_id: string;
      line_start: number;
      line_end: number;
      quote: string;
    }[];
    comparison?: { E: { status: string }; G: { status: string } };
  }[];
  id: string;
  step_id?: string;
  target?: string;
  key?: string;
  label?: string;
  field_id?: string | null;
  entity_id?: string | null;
  attribute?: string | null;
  condition: string;
  expected?: string;
  concern_ids?: string[];
  applicable_operations?: string[];
  failure_variants?: Record<string, string>;
  failure_subtype?: string;
  input_group?: boolean;
  path_input?: { command_id: string; parameter?: string };
  resource_reference?: {
    command_id: string;
    parameter_name: string;
    role: "target" | "parent" | "ancestor" | "dependency" | "unknown";
    reason: string;
  };
  status: string;
  source_refs: SourceRef[];
  rule_id?: string;
  [key: string]: any;
};
export type Decision = {
  id: string;
  level: string;
  pair: string;
  left_id: string;
  right_id: string;
  status: string;
  reason: string;
  origin: string;
};
export type Bundle = {
  version: string;
  case: { id: string; name: string };
  steps: Step[];
  channels: Record<
    Channel,
    {
      concerns: Observation[];
      scenarios: Observation[];
      pending: Observation[];
    }
  >;
  documents: SourceDocument[];
  analysis_profile?: string;
  interface_field_policy?: string;
  input_concern_policy?: string;
  command_bindings?: Record<
    string,
    {
      primary_step_id: string;
      binding_source?: string;
      reason?: string;
      occurrences: string[];
      validation_step_ids?: string[];
      response_step_ids?: string[];
      entity_ids?: string[];
      crud?: string[];
    }
  >;
  operation_units?: {
    id: string;
    name: string;
    command_id?: string;
    step_id: string;
    crud: string[];
  }[];
  field_anchors?: {
    units: { step_id: string; entity: string; attribute: string }[];
  };
  entities?: {
    id: string;
    attributes: {
      name: string;
      type?: string;
      tags?: string[];
      constraints: Field["constraints"];
      source_refs?: SourceRef[];
    }[];
  }[];
  source_classifications?: Partial<
    Record<
      "E" | "GT",
      {
        record_id: string;
        source_id?: string;
        rejected_bindings?: { reason: string }[];
        kind: string;
        condition: string;
        reason: string;
        source_refs: SourceRef[];
      }[]
    >
  >;
  decisions: Decision[];
  pending: Observation[];
  [key: string]: any;
};
export const channelLabels = { E: "原文抽取", G: "方法生成", GT: "测试逆向" };
export const targetLabels: Record<string, string> = {
  sender: "发送方",
  data: "数据",
  receiver: "接收方",
};
export const uid = (prefix: string) =>
  `${prefix}-${globalThis.crypto?.randomUUID?.() || Date.now().toString(36) + Math.random().toString(36).slice(2)}`;
export const copy = <T>(value: T): T => JSON.parse(JSON.stringify(value));
