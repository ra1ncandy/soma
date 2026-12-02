package dag

import "testing"

func TestProtocolForEndpoint(t *testing.T) {
	for base, want := range map[string]string{
		"https://api.anthropic.com/v1":                                      ProtocolAnthropic,
		"https://api.anthropic.com/v1/openai":                               ProtocolOpenAIChat,
		"https://bedrock-mantle.us-east-1.api.aws/anthropic/v1":             ProtocolAnthropic,
		"https://bedrock-mantle.eu-central-1.api.aws/anthropic/v1":          ProtocolAnthropic,
		"https://bedrock-mantle.us-east-1.api.aws/v1":                       ProtocolOpenAIChat, // the host's OpenAI-style path
		"https://bedrock-mantle.us-east-1.api.aws.example.com/anthropic/v1": ProtocolOpenAIChat,
		"http://127.0.0.1:8080/v1#anthropic":                                ProtocolAnthropic,
		"http://127.0.0.1:8080/v1#responses":                                ProtocolOpenAIResponses,
		"https://opencode.ai/zen/go/v1":                                     ProtocolOpenAIChat,
	} {
		if got := ProtocolForEndpoint(base); got != want {
			t.Errorf("%s: got %s, want %s", base, got, want)
		}
	}
	if _, ok := NewProvider("https://bedrock-mantle.us-east-1.api.aws/anthropic/v1", "k").(*AnthropicProvider); !ok {
		t.Error("a bedrock-mantle /anthropic base URL must get the native Messages provider")
	}
}
