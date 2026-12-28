package com.example.dyslexiaapp.document;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

import java.net.http.HttpClient;
import java.time.Duration;

@Configuration
public class DocumentOcrConfiguration {
    @Bean
    HandwritingOcrClient handwritingOcrClient(
            @Value("${app.documents.ml-service-enabled:false}") boolean enabled,
            @Value("${app.documents.ml-service-url:http://localhost:8000}") String baseUrl,
            @Value("${app.documents.ml-service-timeout:5s}") Duration timeout) {
        if (!enabled) return new UnavailableHandwritingOcrClient();
        JdkClientHttpRequestFactory requestFactory = new JdkClientHttpRequestFactory(
                HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(timeout).build());
        requestFactory.setReadTimeout(timeout);
        RestClient restClient = RestClient.builder().baseUrl(baseUrl).requestFactory(requestFactory).build();
        return new HttpHandwritingOcrClient(restClient);
    }
}
