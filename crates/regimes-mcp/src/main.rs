use rmcp::{
    RoleServer, ServerHandler, ServiceExt, model::*, service::RequestContext, transport::stdio,
};
use serde_json::{Value, json};

#[derive(Clone)]
struct Regimes;

fn tools() -> Vec<Tool> {
    let specs = [
        (
            "regimes_discover",
            "Discover available research capabilities and their limitations.",
            json!({"type":"object","properties":{},"additionalProperties":false}),
        ),
        (
            "research_covariance",
            "Compute sample covariance for aligned finite observations.",
            json!({"type":"object","properties":{"x":{"type":"array","items":{"type":"number"}},"y":{"type":"array","items":{"type":"number"}}},"required":["x","y"],"additionalProperties":false}),
        ),
        (
            "research_orthogonality",
            "Compare exposure vectors using a supplied parameter covariance matrix. Reports effective rank and pairwise similarities.",
            json!({"type":"object","properties":{
            "exposures":{"type":"array","items":{"type":"array","items":{"type":"number"}}},
            "covariance":{"type":"array","items":{"type":"array","items":{"type":"number"}}},
            "tolerance":{"type":"number","minimum":0,"maximum":1}},"required":["exposures","covariance","tolerance"],"additionalProperties":false}),
        ),
        (
            "research_conditional",
            "Fit a linear conditional excess-return model to aligned eligible rows. Reports residual variation; predictions are in-sample estimates.",
            json!({"type":"object","properties":{
              "features":{"type":"array","items":{"type":"array","items":{"type":"number"}}},
              "excess":{"type":"array","items":{"type":"number"}},
              "scenario":{"type":"array","items":{"type":"number"}}},
              "required":["features","excess","scenario"],"additionalProperties":false}),
        ),
        (
            "research_historical",
            "Compare completed historical episodes against their benchmark using only data available by the decision date.",
            json!({"type":"object","properties":{
              "episodes":{"type":"array","items":{"type":"object","properties":{
                "start":{"type":"string"},"end":{"type":"string"},"available":{"type":["string","null"]},
                "conditions":{"type":"object","additionalProperties":{"type":"string"}},
                "asset_return":{"type":"number"},"benchmark_return":{"type":"number"}},
                "required":["start","end","available","conditions","asset_return","benchmark_return"]}},
              "conditions":{"type":"object","additionalProperties":{"type":"string"}},
              "decision_date":{"type":"string"}},
              "required":["episodes","conditions","decision_date"],"additionalProperties":false}),
        ),
        (
            "portfolio_evaluate",
            "Evaluate supplied cluster estimates against thresholds and dollar caps. Uses conservative sequential sizing; does not execute trades.",
            json!({"type":"object","properties":{
            "budget":{"type":"number","minimum":0},"default_cap":{"type":"number","minimum":0},
            "overrides":{"type":"object","additionalProperties":{"type":"number","minimum":0}},
            "min_probability":{"type":"number","minimum":0,"maximum":1},"min_excess":{"type":"number"},
            "clusters":{"type":"array","items":{"type":"object","properties":{
                "id":{"type":"string"},"expected_excess":{"type":["number","null"]},
                "probability_outperform":{"type":["number","null"]},"uncertainty":{"type":"number","minimum":0},
                "in_sample":{"type":"boolean"}},"required":["id","expected_excess","probability_outperform","uncertainty","in_sample"],"additionalProperties":false}}
        },"required":["budget","default_cap","min_probability","min_excess","clusters"],"additionalProperties":false}),
        ),
    ];
    specs
        .into_iter()
        .map(|(name, desc, schema)| {
            let obj = schema.as_object().unwrap().clone();
            Tool::new(name, desc, std::sync::Arc::new(obj)).with_annotations(
                ToolAnnotations::new()
                    .read_only(true)
                    .destructive(false)
                    .open_world(false),
            )
        })
        .collect()
}

impl ServerHandler for Regimes {
    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build())
            .with_server_info(Implementation::new("regimes", env!("CARGO_PKG_VERSION")))
            .with_instructions("Start with regimes_discover. Portfolio evaluations use supplied estimates and are proposals only.")
    }
    fn get_tool(&self, name: &str) -> Option<Tool> {
        tools().into_iter().find(|t| t.name == name)
    }
    async fn list_tools(
        &self,
        _: Option<PaginatedRequestParams>,
        _: RequestContext<RoleServer>,
    ) -> Result<ListToolsResult, ErrorData> {
        Ok(ListToolsResult::with_all_items(tools()))
    }
    async fn call_tool(
        &self,
        req: CallToolRequestParams,
        _: RequestContext<RoleServer>,
    ) -> Result<CallToolResponse, ErrorData> {
        let args = Value::Object(req.arguments.unwrap_or_default());
        let result: Result<Value, String> = match req.name.as_ref() {
            "regimes_discover" => Ok(
                json!({"capabilities":["conditional_model","historical_filter","sample_covariance","exposure_orthogonality","supplied_cluster_allocation"],"benchmark_default":"VOO","limitations":["Persistent investigations, ingestion and automated discovery are not yet available."]}),
            ),
            "research_covariance" => {
                #[derive(serde::Deserialize)]
                struct Input {
                    x: Vec<f64>,
                    y: Vec<f64>,
                }
                serde_json::from_value::<Input>(args)
                    .map_err(|e| e.to_string())
                    .and_then(|i| regimes_core::covariance(&i.x, &i.y))
                    .map(|v| json!({"covariance":v}))
            }
            "research_orthogonality" => {
                #[derive(serde::Deserialize)]
                struct Input {
                    exposures: Vec<Vec<f64>>,
                    covariance: Vec<Vec<f64>>,
                    tolerance: f64,
                }
                serde_json::from_value::<Input>(args)
                    .map_err(|e| e.to_string())
                    .and_then(|i| {
                        regimes_core::exposure_geometry(&i.exposures, &i.covariance, i.tolerance)
                    })
                    .and_then(|g| serde_json::to_value(g).map_err(|e| e.to_string()))
            }
            "research_conditional" => {
                #[derive(serde::Deserialize)]
                struct Input {
                    features: Vec<Vec<f64>>,
                    excess: Vec<f64>,
                    scenario: Vec<f64>,
                }
                serde_json::from_value::<Input>(args)
                    .map_err(|e| e.to_string())
                    .and_then(|i| {
                        regimes_core::conditional_fit(&i.features, &i.excess, &i.scenario)
                    })
                    .and_then(|r| serde_json::to_value(r).map_err(|e| e.to_string()))
            }
            "research_historical" => {
                #[derive(serde::Deserialize)]
                struct Input {
                    episodes: Vec<regimes_core::Episode>,
                    conditions: std::collections::BTreeMap<String, String>,
                    decision_date: String,
                }
                serde_json::from_value::<Input>(args)
                    .map_err(|e| e.to_string())
                    .and_then(|i| {
                        regimes_core::historical_filter(
                            &i.episodes,
                            &i.conditions,
                            &i.decision_date,
                        )
                    })
                    .and_then(|r| serde_json::to_value(r).map_err(|e| e.to_string()))
            }
            "portfolio_evaluate" => serde_json::from_value(args)
                .map_err(|e| e.to_string())
                .and_then(|r| regimes_core::allocate(&r))
                .and_then(|p| serde_json::to_value(p).map_err(|e| e.to_string())),
            _ => Err("Unknown tool. Call regimes_discover for available capabilities.".into()),
        };
        Ok(CallToolResponse::Complete(match result {
            Ok(v) => CallToolResult::structured(v),
            Err(e) => CallToolResult::structured_error(json!({"error":e})),
        }))
    }
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    Regimes.serve(stdio()).await?.waiting().await?;
    Ok(())
}
