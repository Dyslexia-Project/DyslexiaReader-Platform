package com.example.dyslexiaapp.document;

import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.test.web.client.MockRestServiceServer;
import org.springframework.web.client.RestClient;

import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.content;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.method;
import static org.springframework.test.web.client.match.MockRestRequestMatchers.requestTo;
import static org.springframework.test.web.client.response.MockRestResponseCreators.withSuccess;

class HttpHandwritingOcrClientTest {
    @Test
    void sendsMultipartAndParsesMlResponse() throws Exception {
        RestClient.Builder builder = RestClient.builder().baseUrl("http://ml-service:8000");
        MockRestServiceServer server = MockRestServiceServer.bindTo(builder).build();
        server.expect(requestTo("http://ml-service:8000/ml/v1/handwriting/recognize"))
                .andExpect(method(HttpMethod.POST))
                .andExpect(content().contentTypeCompatibleWith(MediaType.MULTIPART_FORM_DATA))
                .andRespond(withSuccess("""
                        {"rawText":"bird","reconstructedText":"bird","overallConfidence":0.9,
                         "extractionEngine":"crnn-bilstm-ctc","wordSpans":[]}
                        """, MediaType.APPLICATION_JSON));

        var result = new HttpHandwritingOcrClient(builder.build())
                .recognizePng(new byte[] {1, 2, 3}, "ppocrv6", "en-US", "PRINTED_IMAGE");
        assertThat(result).isPresent();
        assertThat(result.orElseThrow().rawText()).isEqualTo("bird");
        server.verify();
    }

    @Test
    void configuredClientUsesHttp11AndSendsExpectedFormParts() throws Exception {
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        AtomicReference<String> upgrade = new AtomicReference<>();
        AtomicReference<String> multipart = new AtomicReference<>();
        server.createContext("/ml/v1/handwriting/recognize", exchange -> {
            upgrade.set(exchange.getRequestHeaders().getFirst("Upgrade"));
            multipart.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.ISO_8859_1));
            byte[] body = """
                    {"rawText":"bird","reconstructedText":"bird","overallConfidence":0.9,
                     "extractionEngine":"crnn-bilstm-ctc","wordSpans":[]}
                    """.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type", "application/json");
            exchange.sendResponseHeaders(200, body.length);
            try (var output = exchange.getResponseBody()) { output.write(body); }
        });
        server.start();
        try {
            String url = "http://127.0.0.1:" + server.getAddress().getPort();
            var client = new DocumentOcrConfiguration().handwritingOcrClient(true, url, Duration.ofSeconds(5));
            assertThat(client.recognizePng(new byte[] {1, 2, 3}, "ppocrv6", "en-US", "PRINTED_IMAGE"))
                    .isPresent();
            assertThat(upgrade.get()).isNull();
            assertThat(multipart.get()).contains("name=\"file\"", "name=\"model\"", "ppocrv6",
                    "name=\"language\"", "en-US", "name=\"source_type\"", "PRINTED_IMAGE");
        } finally {
            server.stop(0);
        }
    }
}
