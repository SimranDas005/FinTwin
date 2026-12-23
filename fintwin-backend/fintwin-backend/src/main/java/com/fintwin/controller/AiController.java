package com.fintwin.controller;

import com.fintwin.dto.AiChatRequest;
import com.fintwin.dto.AiChatResponse;
import com.fintwin.dto.ApiResponse;
import com.fintwin.service.AiService;
import jakarta.validation.Valid;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.core.userdetails.UserDetails;
import org.springframework.web.bind.annotation.CrossOrigin;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * REST controller for the LLM-backed financial assistant.
 */
@RestController
@RequestMapping("/api/ai")
@CrossOrigin(origins = "*", maxAge = 3600)
public class AiController {

    private final AiService aiService;

    public AiController(AiService aiService) {
        this.aiService = aiService;
    }

    /**
     * Answer a finance question using the authenticated user's financial snapshot.
     */
    @PostMapping("/chat")
    public ResponseEntity<ApiResponse<AiChatResponse>> chat(
            @Valid @RequestBody AiChatRequest request,
            @AuthenticationPrincipal UserDetails userDetails) {

        AiChatResponse response = aiService.chat(userDetails.getUsername(), request.getQuestion());
        return ResponseEntity.ok(ApiResponse.success("AI response generated", response));
    }
}
