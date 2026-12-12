#pragma once
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <shellapi.h>
#include <bcrypt.h>
#include <wincrypt.h>
#include <wincred.h>
#include <winhttp.h>
#include <shlobj.h>
#include <string>
#include <vector>
#include <thread>
#include <mutex>
#include <fstream>
#include <sstream>
#include <ctime>
#include "json.hpp"

#pragma comment(lib, "ws2_32.lib")
#pragma comment(lib, "bcrypt.lib")
#pragma comment(lib, "crypt32.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "winhttp.lib")

// Custom UI notification messages posted from background worker threads
#define WM_AUTH_COMPLETE    (WM_USER + 30)
#define WM_PROFILE_SYNCED   (WM_USER + 31)

namespace AuthAndProfileSync {

    struct OAuthConfig {
        std::wstring authHost = L"localhost";
        INTERNET_PORT authPort = 8000;
        std::wstring authorizePath = L"/oauth/authorize";
        std::wstring tokenPath = L"/oauth/token";
        bool useHttps = false;
        std::string clientId = "dyslexia-reader-desktop";
        std::string scope = "openid profile offline_access";
    };

    struct ApiConfig {
        std::wstring host = L"localhost";
        INTERNET_PORT port = 8000;
        std::wstring profilePath = L"/api/v1/profile";
        bool useHttps = false;
    };

    struct TokenSet {
        std::string accessToken;
        std::string refreshToken;
        std::int64_t expiresAtUnix = 0;
    };

    struct ReadingProfile {
        std::string mode = "floating";
        int fontSize = 18;
        double lineSpacing = 1.5;
        double letterSpacing = 0.05;
        std::string theme = "cream";
        std::string etag;
    };

    struct AuthResult {
        bool success = false;
        std::wstring statusMessage;
        std::wstring accessToken;
    };

    struct ProfileSyncResult {
        bool success = false;
        bool conflictDetected = false;
        std::wstring statusMessage;
        ReadingProfile profile;
    };

    inline OAuthConfig g_oauthConfig;
    inline ApiConfig g_apiConfig;
    inline std::mutex g_stateMutex;
    inline TokenSet g_tokens;
    inline ReadingProfile g_currentProfile;

    inline const wchar_t* CREDENTIAL_TARGET_NAME = L"DyslexiaReader-Desktop/OAuthTokens";

    // UTF-16 <-> UTF-8 helpers
    inline std::string WideToUtf8(const std::wstring& wide) {
        if (wide.empty()) return "";
        int len = WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), nullptr, 0, nullptr, nullptr);
        if (len <= 0) return "";
        std::string utf8(len, '\0');
        WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), &utf8[0], len, nullptr, nullptr);
        return utf8;
    }

    inline std::wstring Utf8ToWide(const std::string& utf8) {
        if (utf8.empty()) return L"";
        int len = MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), nullptr, 0);
        if (len <= 0) return L"";
        std::wstring wide(len, L'\0');
        MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), &wide[0], len);
        return wide;
    }

    // RFC 7636 Base64URL encoding (no padding)
    inline std::string Base64UrlEncode(const BYTE* data, size_t len) {
        static const char* kAlphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        std::string out;
        out.reserve(((len + 2) / 3) * 4);

        size_t i = 0;
        while (i + 3 <= len) {
            uint32_t triple = (static_cast<uint32_t>(data[i]) << 16) |
                (static_cast<uint32_t>(data[i + 1]) << 8) |
                static_cast<uint32_t>(data[i + 2]);
            out.push_back(kAlphabet[(triple >> 18) & 0x3F]);
            out.push_back(kAlphabet[(triple >> 12) & 0x3F]);
            out.push_back(kAlphabet[(triple >> 6) & 0x3F]);
            out.push_back(kAlphabet[triple & 0x3F]);
            i += 3;
        }

        size_t rem = len - i;
        if (rem == 1) {
            uint32_t triple = static_cast<uint32_t>(data[i]) << 16;
            out.push_back(kAlphabet[(triple >> 18) & 0x3F]);
            out.push_back(kAlphabet[(triple >> 12) & 0x3F]);
        }
        else if (rem == 2) {
            uint32_t triple = (static_cast<uint32_t>(data[i]) << 16) |
                (static_cast<uint32_t>(data[i + 1]) << 8);
            out.push_back(kAlphabet[(triple >> 18) & 0x3F]);
            out.push_back(kAlphabet[(triple >> 12) & 0x3F]);
            out.push_back(kAlphabet[(triple >> 6) & 0x3F]);
        }
        return out;
    }

    // Generate cryptographically random Base64URL token
    inline bool GenerateRandomBase64Url(size_t numBytes, std::string& outStr) {
        std::vector<BYTE> buf(numBytes);
        if (!BCRYPT_SUCCESS(BCryptGenRandom(nullptr, buf.data(), static_cast<ULONG>(buf.size()), BCRYPT_USE_SYSTEM_PREFERRED_RNG))) {
            return false;
        }
        outStr = Base64UrlEncode(buf.data(), buf.size());
        return true;
    }

    // Compute S256 PKCE code_challenge = BASE64URL(SHA256(ASCII(code_verifier)))
    inline bool ComputePkceChallengeS256(const std::string& verifier, std::string& outChallenge) {
        BCRYPT_ALG_HANDLE hAlg = nullptr;
        BCRYPT_HASH_HANDLE hHash = nullptr;
        DWORD hashObjectSize = 0;
        DWORD dataLen = 0;
        DWORD hashLen = 0;

        if (!BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&hAlg, BCRYPT_SHA256_ALGORITHM, nullptr, 0))) {
            return false;
        }

        bool ok = false;
        if (BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&hashObjectSize), sizeof(DWORD), &dataLen, 0)) &&
            BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_HASH_LENGTH, reinterpret_cast<PUCHAR>(&hashLen), sizeof(DWORD), &dataLen, 0))) {

            std::vector<BYTE> hashObject(hashObjectSize);
            std::vector<BYTE> hashDigest(hashLen);

            if (BCRYPT_SUCCESS(BCryptCreateHash(hAlg, &hHash, hashObject.data(), hashObjectSize, nullptr, 0, 0))) {
                if (BCRYPT_SUCCESS(BCryptHashData(hHash, reinterpret_cast<PUCHAR>(const_cast<char*>(verifier.data())), static_cast<ULONG>(verifier.size()), 0)) &&
                    BCRYPT_SUCCESS(BCryptFinishHash(hHash, hashDigest.data(), hashLen, 0))) {
                    outChallenge = Base64UrlEncode(hashDigest.data(), hashDigest.size());
                    ok = true;
                }
                BCryptDestroyHash(hHash);
            }
        }

        BCryptCloseAlgorithmProvider(hAlg, 0);
        return ok;
    }

    // URL-encode query/form parameters
    inline std::string UrlEncode(const std::string& value) {
        std::ostringstream escaped;
        escaped.fill('0');
        escaped << std::hex << std::uppercase;
        for (unsigned char c : value) {
            if (isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
                escaped << c;
            }
            else {
                escaped << '%' << std::setw(2) << static_cast<int>(c);
            }
        }
        return escaped.str();
    }

    // Extract a query parameter from a loopback callback path ("/callback?code=...&state=...")
    inline std::string ExtractQueryParam(const std::string& target, const std::string& key) {
        size_t qPos = target.find('?');
        if (qPos == std::string::npos) return "";
        std::string query = target.substr(qPos + 1);
        std::string prefix = key + "=";

        size_t start = 0;
        while (start < query.size()) {
            size_t amp = query.find('&', start);
            std::string pair = (amp == std::string::npos) ? query.substr(start) : query.substr(start, amp - start);
            if (pair.rfind(prefix, 0) == 0) {
                return pair.substr(prefix.size());
            }
            if (amp == std::string::npos) break;
            start = amp + 1;
        }
        return "";
    }

    // Encrypt tokens with Windows DPAPI and store in Windows Credential Manager
    inline bool SaveTokensSecurely(const TokenSet& tokens) {
        nlohmann::json j;
        j["access_token"] = tokens.accessToken;
        j["refresh_token"] = tokens.refreshToken;
        j["expires_at"] = tokens.expiresAtUnix;
        std::string serialized = j.dump();

        DATA_BLOB inputBlob = {};
        inputBlob.pbData = reinterpret_cast<BYTE*>(const_cast<char*>(serialized.data()));
        inputBlob.cbData = static_cast<DWORD>(serialized.size());

        DATA_BLOB encryptedBlob = {};
        if (!CryptProtectData(&inputBlob, L"DyslexiaReaderOAuth", nullptr, nullptr, nullptr, CRYPTPROTECT_UI_FORBIDDEN, &encryptedBlob)) {
            return false;
        }

        CREDENTIALW cred = {};
        cred.Type = CRED_TYPE_GENERIC;
        cred.TargetName = const_cast<LPWSTR>(CREDENTIAL_TARGET_NAME);
        cred.CredentialBlobSize = encryptedBlob.cbData;
        cred.CredentialBlob = encryptedBlob.pbData;
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE;
        cred.UserName = const_cast<LPWSTR>(L"DyslexiaReaderUser");

        BOOL written = CredWriteW(&cred, 0);
        LocalFree(encryptedBlob.pbData);
        return written == TRUE;
    }

    // Load encrypted tokens from Windows Credential Manager and decrypt via DPAPI
    inline bool LoadTokensSecurely(TokenSet& outTokens) {
        PCREDENTIALW pCred = nullptr;
        if (!CredReadW(CREDENTIAL_TARGET_NAME, CRED_TYPE_GENERIC, 0, &pCred) || !pCred) {
            return false;
        }

        DATA_BLOB encryptedBlob = {};
        encryptedBlob.pbData = pCred->CredentialBlob;
        encryptedBlob.cbData = pCred->CredentialBlobSize;

        DATA_BLOB decryptedBlob = {};
        bool ok = false;
        if (CryptUnprotectData(&encryptedBlob, nullptr, nullptr, nullptr, nullptr, CRYPTPROTECT_UI_FORBIDDEN, &decryptedBlob)) {
            try {
                std::string jsonStr(reinterpret_cast<char*>(decryptedBlob.pbData), decryptedBlob.cbData);
                auto j = nlohmann::json::parse(jsonStr);
                outTokens.accessToken = j.value("access_token", "");
                outTokens.refreshToken = j.value("refresh_token", "");
                outTokens.expiresAtUnix = j.value("expires_at", static_cast<std::int64_t>(0));
                ok = !outTokens.accessToken.empty();
            }
            catch (...) {
                ok = false;
            }
            SecureZeroMemory(decryptedBlob.pbData, decryptedBlob.cbData);
            LocalFree(decryptedBlob.pbData);
        }

        CredFree(pCred);
        return ok;
    }

    // Remove stored credentials on sign-out
    inline void ClearStoredTokens() {
        CredDeleteW(CREDENTIAL_TARGET_NAME, CRED_TYPE_GENERIC, 0);
        std::lock_guard<std::mutex> lock(g_stateMutex);
        g_tokens = TokenSet{};
    }

    // Exchange authorization_code + code_verifier via WinHTTP POST
    inline bool ExchangeCodeForTokens(
        const std::string& code,
        const std::string& redirectUri,
        const std::string& codeVerifier,
        TokenSet& outTokens,
        std::wstring& outError) {

        std::string formBody =
            "grant_type=authorization_code"
            "&client_id=" + UrlEncode(g_oauthConfig.clientId) +
            "&code=" + UrlEncode(code) +
            "&redirect_uri=" + UrlEncode(redirectUri) +
            "&code_verifier=" + UrlEncode(codeVerifier);

        HINTERNET hSession = WinHttpOpen(L"DyslexiaReader-Desktop/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
        if (!hSession) {
            outError = L"WinHTTP session initialization failed.";
            return false;
        }

        WinHttpSetTimeouts(hSession, 5000, 5000, 10000, 15000);
        HINTERNET hConnect = WinHttpConnect(hSession, g_oauthConfig.authHost.c_str(), g_oauthConfig.authPort, 0);
        if (!hConnect) {
            WinHttpCloseHandle(hSession);
            outError = L"Unable to reach OAuth token endpoint.";
            return false;
        }

        DWORD flags = g_oauthConfig.useHttps ? WINHTTP_FLAG_SECURE : 0;
        HINTERNET hRequest = WinHttpOpenRequest(hConnect, L"POST", g_oauthConfig.tokenPath.c_str(), nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
        if (!hRequest) {
            WinHttpCloseHandle(hConnect);
            WinHttpCloseHandle(hSession);
            outError = L"Failed to build OAuth token request.";
            return false;
        }

        const wchar_t* headers = L"Content-Type: application/x-www-form-urlencoded\r\n";
        BOOL sent = WinHttpSendRequest(
            hRequest,
            headers,
            static_cast<DWORD>(-1L),
            const_cast<char*>(formBody.data()),
            static_cast<DWORD>(formBody.size()),
            static_cast<DWORD>(formBody.size()),
            0);

        bool success = false;
        if (sent && WinHttpReceiveResponse(hRequest, nullptr)) {
            DWORD statusCode = 0;
            DWORD statusSize = sizeof(statusCode);
            WinHttpQueryHeaders(hRequest, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, WINHTTP_HEADER_NAME_BY_INDEX, &statusCode, &statusSize, WINHTTP_NO_HEADER_INDEX);

            std::string responseBody;
            DWORD bytesAvailable = 0;
            while (WinHttpQueryDataAvailable(hRequest, &bytesAvailable) && bytesAvailable > 0) {
                std::vector<char> chunk(bytesAvailable);
                DWORD bytesRead = 0;
                if (WinHttpReadData(hRequest, chunk.data(), bytesAvailable, &bytesRead) && bytesRead > 0) {
                    responseBody.append(chunk.data(), bytesRead);
                }
            }

            if (statusCode >= 200 && statusCode < 300) {
                try {
                    auto j = nlohmann::json::parse(responseBody);
                    outTokens.accessToken = j.value("access_token", "");
                    outTokens.refreshToken = j.value("refresh_token", "");
                    int expiresIn = j.value("expires_in", 3600);
                    outTokens.expiresAtUnix = static_cast<std::int64_t>(std::time(nullptr)) + expiresIn;
                    if (!outTokens.accessToken.empty()) {
                        success = true;
                    }
                    else {
                        outError = L"Token response missing access_token.";
                    }
                }
                catch (...) {
                    outError = L"Invalid JSON returned by OAuth token endpoint.";
                }
            }
            else {
                outError = L"OAuth token exchange failed with HTTP " + std::to_wstring(statusCode);
            }
        }
        else {
            outError = L"Network error during OAuth token exchange.";
        }

        WinHttpCloseHandle(hRequest);
        WinHttpCloseHandle(hConnect);
        WinHttpCloseHandle(hSession);
        return success;
    }

    // Start OAuth 2.0 PKCE loopback login flow in a background thread
    inline void StartPkceLoginAsync(HWND hwndNotify) {
        std::thread([hwndNotify]() {
            auto* result = new AuthResult();

            std::string codeVerifier;
            std::string codeChallenge;
            std::string expectedState;
            if (!GenerateRandomBase64Url(32, codeVerifier) ||
                !ComputePkceChallengeS256(codeVerifier, codeChallenge) ||
                !GenerateRandomBase64Url(16, expectedState)) {
                result->success = false;
                result->statusMessage = L"Cryptographic PKCE parameter generation failed.";
                PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                return;
            }

            WSADATA wsaData = {};
            if (WSAStartup(MAKEWORD(2, 2), &wsaData) != 0) {
                result->success = false;
                result->statusMessage = L"Winsock initialization failed for loopback listener.";
                PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                return;
            }

            SOCKET listenSock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
            if (listenSock == INVALID_SOCKET) {
                WSACleanup();
                result->success = false;
                result->statusMessage = L"Failed to create loopback socket.";
                PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                return;
            }

            sockaddr_in addr = {};
            addr.sin_family = AF_INET;
            inet_pton(AF_INET, "127.0.0.1", &addr.sin_addr);
            addr.sin_port = 0; // Ephemeral port assigned by OS

            if (bind(listenSock, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == SOCKET_ERROR ||
                listen(listenSock, 1) == SOCKET_ERROR) {
                closesocket(listenSock);
                WSACleanup();
                result->success = false;
                result->statusMessage = L"Failed to bind loopback callback listener.";
                PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                return;
            }

            sockaddr_in boundAddr = {};
            int boundLen = sizeof(boundAddr);
            getsockname(listenSock, reinterpret_cast<sockaddr*>(&boundAddr), &boundLen);
            unsigned short port = ntohs(boundAddr.sin_port);

            std::string redirectUri = "http://127.0.0.1:" + std::to_string(port) + "/callback";
            std::string scheme = g_oauthConfig.useHttps ? "https://" : "http://";
            std::string authorizeUrl =
                scheme + WideToUtf8(g_oauthConfig.authHost) + ":" + std::to_string(g_oauthConfig.authPort) +
                WideToUtf8(g_oauthConfig.authorizePath) +
                "?response_type=code" +
                "&client_id=" + UrlEncode(g_oauthConfig.clientId) +
                "&redirect_uri=" + UrlEncode(redirectUri) +
                "&scope=" + UrlEncode(g_oauthConfig.scope) +
                "&state=" + UrlEncode(expectedState) +
                "&code_challenge=" + UrlEncode(codeChallenge) +
                "&code_challenge_method=S256";

            // Open system default browser
            std::wstring authorizeUrlW = Utf8ToWide(authorizeUrl);
            ShellExecuteW(nullptr, L"open", authorizeUrlW.c_str(), nullptr, nullptr, SW_SHOWNORMAL);

            // Wait up to 120 seconds for browser callback
            fd_set readSet;
            FD_ZERO(&readSet);
            FD_SET(listenSock, &readSet);
            timeval timeout = { 120, 0 };

            int sel = select(0, &readSet, nullptr, nullptr, &timeout);
            if (sel <= 0) {
                closesocket(listenSock);
                WSACleanup();
                result->success = false;
                result->statusMessage = L"Sign-in timed out waiting for browser callback.";
                PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                return;
            }

            SOCKET clientSock = accept(listenSock, nullptr, nullptr);
            closesocket(listenSock);

            if (clientSock == INVALID_SOCKET) {
                WSACleanup();
                result->success = false;
                result->statusMessage = L"Failed to accept loopback callback connection.";
                PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                return;
            }

            char reqBuf[4096] = {};
            int received = recv(clientSock, reqBuf, sizeof(reqBuf) - 1, 0);
            std::string requestLine;
            if (received > 0) {
                std::string rawReq(reqBuf, received);
                size_t lineEnd = rawReq.find("\r\n");
                requestLine = (lineEnd == std::string::npos) ? rawReq : rawReq.substr(0, lineEnd);
            }

            // Parse "GET /callback?code=...&state=... HTTP/1.1"
            std::string targetPath;
            size_t sp1 = requestLine.find(' ');
            size_t sp2 = (sp1 == std::string::npos) ? std::string::npos : requestLine.find(' ', sp1 + 1);
            if (sp1 != std::string::npos && sp2 != std::string::npos) {
                targetPath = requestLine.substr(sp1 + 1, sp2 - sp1 - 1);
            }

            std::string code = ExtractQueryParam(targetPath, "code");
            std::string state = ExtractQueryParam(targetPath, "state");
            bool validCallback = (!code.empty() && state == expectedState);

            std::string htmlBody = validCallback
                ? "<html><body style='font-family:sans-serif;padding:2rem;'><h2>Sign-in complete</h2><p>You may close this tab and return to Dyslexia Reader.</p></body></html>"
                : "<html><body style='font-family:sans-serif;padding:2rem;'><h2>Authentication failed</h2><p>Invalid state or missing authorization code.</p></body></html>";

            std::string httpResp =
                std::string(validCallback ? "HTTP/1.1 200 OK\r\n" : "HTTP/1.1 400 Bad Request\r\n") +
                "Content-Type: text/html; charset=utf-8\r\n"
                "Connection: close\r\n"
                "Content-Length: " + std::to_string(htmlBody.size()) + "\r\n\r\n" +
                htmlBody;

            send(clientSock, httpResp.data(), static_cast<int>(httpResp.size()), 0);
            closesocket(clientSock);
            WSACleanup();

            if (!validCallback) {
                result->success = false;
                result->statusMessage = L"OAuth callback rejected due to state mismatch.";
                PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
                return;
            }

            TokenSet newTokens;
            std::wstring exchangeErr;
            if (ExchangeCodeForTokens(code, redirectUri, codeVerifier, newTokens, exchangeErr)) {
                SaveTokensSecurely(newTokens);
                {
                    std::lock_guard<std::mutex> lock(g_stateMutex);
                    g_tokens = newTokens;
                }
                result->success = true;
                result->accessToken = Utf8ToWide(newTokens.accessToken);
                result->statusMessage = L"Signed in securely (DPAPI + Credential Manager)";
            }
            else {
                result->success = false;
                result->statusMessage = exchangeErr;
            }

            PostMessageW(hwndNotify, WM_AUTH_COMPLETE, 0, reinterpret_cast<LPARAM>(result));
            }).detach();
    }

    // Persist non-sensitive reading profile + ETag in %LOCALAPPDATA%
    inline void SaveLocalProfileCache(const ReadingProfile& profile) {
        char localAppData[MAX_PATH];
        if (SUCCEEDED(SHGetFolderPathA(nullptr, CSIDL_LOCAL_APPDATA, nullptr, 0, localAppData))) {
            std::string dir = std::string(localAppData) + "\\DyslexiaReader";
            CreateDirectoryA(dir.c_str(), nullptr);
            std::string filePath = dir + "\\reading-profile.json";

            nlohmann::json j;
            j["mode"] = profile.mode;
            j["fontSize"] = profile.fontSize;
            j["lineSpacing"] = profile.lineSpacing;
            j["letterSpacing"] = profile.letterSpacing;
            j["theme"] = profile.theme;
            j["etag"] = profile.etag;

            std::ofstream out(filePath);
            if (out.is_open()) {
                out << j.dump(4);
            }
        }
    }

    inline void LoadLocalProfileCache(ReadingProfile& outProfile) {
        char localAppData[MAX_PATH];
        if (SUCCEEDED(SHGetFolderPathA(nullptr, CSIDL_LOCAL_APPDATA, nullptr, 0, localAppData))) {
            std::string filePath = std::string(localAppData) + "\\DyslexiaReader\\reading-profile.json";
            std::ifstream in(filePath);
            if (in.is_open()) {
                try {
                    nlohmann::json j;
                    in >> j;
                    outProfile.mode = j.value("mode", outProfile.mode);
                    outProfile.fontSize = j.value("fontSize", outProfile.fontSize);
                    outProfile.lineSpacing = j.value("lineSpacing", outProfile.lineSpacing);
                    outProfile.letterSpacing = j.value("letterSpacing", outProfile.letterSpacing);
                    outProfile.theme = j.value("theme", outProfile.theme);
                    outProfile.etag = j.value("etag", outProfile.etag);
                }
                catch (...) {
                    // Keep defaults if local cache is malformed
                }
            }
        }
    }

    // Helper: Query ETag header from WinHTTP response
    inline std::string QueryResponseETag(HINTERNET hRequest) {
        DWORD size = 0;
        WinHttpQueryHeaders(hRequest, WINHTTP_QUERY_ETAG, WINHTTP_HEADER_NAME_BY_INDEX, nullptr, &size, WINHTTP_NO_HEADER_INDEX);
        if (GetLastError() == ERROR_INSUFFICIENT_BUFFER && size > sizeof(wchar_t)) {
            std::wstring etagW(size / sizeof(wchar_t), L'\0');
            if (WinHttpQueryHeaders(hRequest, WINHTTP_QUERY_ETAG, WINHTTP_HEADER_NAME_BY_INDEX, &etagW[0], &size, WINHTTP_NO_HEADER_INDEX)) {
                while (!etagW.empty() && etagW.back() == L'\0') etagW.pop_back();
                return WideToUtf8(etagW);
            }
        }
        return "";
    }

    // Synchronous internal GET /api/v1/profile
    inline bool FetchProfileInternal(const std::string& accessToken, ReadingProfile& outProfile, std::wstring& outMessage) {
        HINTERNET hSession = WinHttpOpen(L"DyslexiaReader-Desktop/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
        if (!hSession) {
            outMessage = L"WinHTTP initialization failed.";
            return false;
        }
        WinHttpSetTimeouts(hSession, 5000, 5000, 10000, 15000);

        HINTERNET hConnect = WinHttpConnect(hSession, g_apiConfig.host.c_str(), g_apiConfig.port, 0);
        if (!hConnect) {
            WinHttpCloseHandle(hSession);
            outMessage = L"Failed to connect to profile sync service.";
            return false;
        }

        DWORD flags = g_apiConfig.useHttps ? WINHTTP_FLAG_SECURE : 0;
        HINTERNET hRequest = WinHttpOpenRequest(hConnect, L"GET", g_apiConfig.profilePath.c_str(), nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
        if (!hRequest) {
            WinHttpCloseHandle(hConnect);
            WinHttpCloseHandle(hSession);
            outMessage = L"Failed to build profile GET request.";
            return false;
        }

        if (!accessToken.empty()) {
            std::wstring authHeader = L"Authorization: Bearer " + Utf8ToWide(accessToken) + L"\r\n";
            WinHttpAddRequestHeaders(hRequest, authHeader.c_str(), static_cast<DWORD>(-1L), WINHTTP_ADDREQ_FLAG_ADD | WINHTTP_ADDREQ_FLAG_REPLACE);
        }

        bool ok = false;
        if (WinHttpSendRequest(hRequest, WINHTTP_NO_ADDITIONAL_HEADERS, 0, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) &&
            WinHttpReceiveResponse(hRequest, nullptr)) {

            DWORD statusCode = 0;
            DWORD statusSize = sizeof(statusCode);
            WinHttpQueryHeaders(hRequest, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, WINHTTP_HEADER_NAME_BY_INDEX, &statusCode, &statusSize, WINHTTP_NO_HEADER_INDEX);

            std::string body;
            DWORD avail = 0;
            while (WinHttpQueryDataAvailable(hRequest, &avail) && avail > 0) {
                std::vector<char> chunk(avail);
                DWORD read = 0;
                if (WinHttpReadData(hRequest, chunk.data(), avail, &read) && read > 0) {
                    body.append(chunk.data(), read);
                }
            }

            if (statusCode == 200) {
                try {
                    auto j = nlohmann::json::parse(body);
                    outProfile.mode = j.value("mode", outProfile.mode);
                    outProfile.fontSize = j.value("fontSize", outProfile.fontSize);
                    outProfile.lineSpacing = j.value("lineSpacing", outProfile.lineSpacing);
                    outProfile.letterSpacing = j.value("letterSpacing", outProfile.letterSpacing);
                    outProfile.theme = j.value("theme", outProfile.theme);
                    std::string etag = QueryResponseETag(hRequest);
                    if (!etag.empty()) outProfile.etag = etag;
                    ok = true;
                    outMessage = L"Profile synced from server";
                }
                catch (...) {
                    outMessage = L"Invalid JSON in profile response.";
                }
            }
            else {
                outMessage = L"Profile GET failed with HTTP " + std::to_wstring(statusCode);
            }
        }
        else {
            outMessage = L"Network error while fetching profile.";
        }

        WinHttpCloseHandle(hRequest);
        WinHttpCloseHandle(hConnect);
        WinHttpCloseHandle(hSession);
        return ok;
    }

    // Asynchronous GET /api/v1/profile
    inline void PullProfileAsync(HWND hwndNotify) {
        std::thread([hwndNotify]() {
            auto* res = new ProfileSyncResult();
            std::string token;
            ReadingProfile prof;
            {
                std::lock_guard<std::mutex> lock(g_stateMutex);
                token = g_tokens.accessToken;
                prof = g_currentProfile;
            }

            if (FetchProfileInternal(token, prof, res->statusMessage)) {
                {
                    std::lock_guard<std::mutex> lock(g_stateMutex);
                    g_currentProfile = prof;
                }
                SaveLocalProfileCache(prof);
                res->success = true;
                res->profile = prof;
            }
            else {
                res->success = false;
            }

            PostMessageW(hwndNotify, WM_PROFILE_SYNCED, 0, reinterpret_cast<LPARAM>(res));
            }).detach();
    }

    // Asynchronous PUT /api/v1/profile with optimistic concurrency (If-Match: <ETag>)
    // Automatically resolves 412 Precondition Failed by re-fetching latest server profile
    inline void PushProfileWithETagAsync(HWND hwndNotify, ReadingProfile updatedProfile) {
        std::thread([hwndNotify, prof = std::move(updatedProfile)]() mutable {
            auto* res = new ProfileSyncResult();
            std::string token;
            {
                std::lock_guard<std::mutex> lock(g_stateMutex);
                token = g_tokens.accessToken;
                if (prof.etag.empty()) {
                    prof.etag = g_currentProfile.etag;
                }
            }

            nlohmann::json payloadJson;
            payloadJson["mode"] = prof.mode;
            payloadJson["fontSize"] = prof.fontSize;
            payloadJson["lineSpacing"] = prof.lineSpacing;
            payloadJson["letterSpacing"] = prof.letterSpacing;
            payloadJson["theme"] = prof.theme;
            std::string bodyUtf8 = payloadJson.dump();

            HINTERNET hSession = WinHttpOpen(L"DyslexiaReader-Desktop/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY, WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
            if (!hSession) {
                res->success = false;
                res->statusMessage = L"WinHTTP initialization failed.";
                PostMessageW(hwndNotify, WM_PROFILE_SYNCED, 0, reinterpret_cast<LPARAM>(res));
                return;
            }
            WinHttpSetTimeouts(hSession, 5000, 5000, 10000, 15000);

            HINTERNET hConnect = WinHttpConnect(hSession, g_apiConfig.host.c_str(), g_apiConfig.port, 0);
            if (!hConnect) {
                WinHttpCloseHandle(hSession);
                res->success = false;
                res->statusMessage = L"Failed to connect to profile sync service.";
                PostMessageW(hwndNotify, WM_PROFILE_SYNCED, 0, reinterpret_cast<LPARAM>(res));
                return;
            }

            DWORD flags = g_apiConfig.useHttps ? WINHTTP_FLAG_SECURE : 0;
            HINTERNET hRequest = WinHttpOpenRequest(hConnect, L"PUT", g_apiConfig.profilePath.c_str(), nullptr, WINHTTP_NO_REFERER, WINHTTP_DEFAULT_ACCEPT_TYPES, flags);
            if (!hRequest) {
                WinHttpCloseHandle(hConnect);
                WinHttpCloseHandle(hSession);
                res->success = false;
                res->statusMessage = L"Failed to build profile PUT request.";
                PostMessageW(hwndNotify, WM_PROFILE_SYNCED, 0, reinterpret_cast<LPARAM>(res));
                return;
            }

            WinHttpAddRequestHeaders(hRequest, L"Content-Type: application/json\r\n", static_cast<DWORD>(-1L), WINHTTP_ADDREQ_FLAG_ADD | WINHTTP_ADDREQ_FLAG_REPLACE);
            if (!token.empty()) {
                std::wstring authHeader = L"Authorization: Bearer " + Utf8ToWide(token) + L"\r\n";
                WinHttpAddRequestHeaders(hRequest, authHeader.c_str(), static_cast<DWORD>(-1L), WINHTTP_ADDREQ_FLAG_ADD | WINHTTP_ADDREQ_FLAG_REPLACE);
            }
            if (!prof.etag.empty()) {
                std::wstring ifMatchHeader = L"If-Match: " + Utf8ToWide(prof.etag) + L"\r\n";
                WinHttpAddRequestHeaders(hRequest, ifMatchHeader.c_str(), static_cast<DWORD>(-1L), WINHTTP_ADDREQ_FLAG_ADD | WINHTTP_ADDREQ_FLAG_REPLACE);
            }

            BOOL sent = WinHttpSendRequest(
                hRequest,
                WINHTTP_NO_ADDITIONAL_HEADERS,
                0,
                const_cast<char*>(bodyUtf8.data()),
                static_cast<DWORD>(bodyUtf8.size()),
                static_cast<DWORD>(bodyUtf8.size()),
                0);

            if (sent && WinHttpReceiveResponse(hRequest, nullptr)) {
                DWORD statusCode = 0;
                DWORD statusSize = sizeof(statusCode);
                WinHttpQueryHeaders(hRequest, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER, WINHTTP_HEADER_NAME_BY_INDEX, &statusCode, &statusSize, WINHTTP_NO_HEADER_INDEX);

                if (statusCode == 200 || statusCode == 204) {
                    std::string newETag = QueryResponseETag(hRequest);
                    if (!newETag.empty()) prof.etag = newETag;
                    {
                        std::lock_guard<std::mutex> lock(g_stateMutex);
                        g_currentProfile = prof;
                    }
                    SaveLocalProfileCache(prof);
                    res->success = true;
                    res->profile = prof;
                    res->statusMessage = L"Profile saved with ETag concurrency check";
                }
                else if (statusCode == 412) {
                    // Optimistic concurrency conflict: refresh latest version from server
                    ReadingProfile latest = prof;
                    std::wstring fetchMsg;
                    if (FetchProfileInternal(token, latest, fetchMsg)) {
                        {
                            std::lock_guard<std::mutex> lock(g_stateMutex);
                            g_currentProfile = latest;
                        }
                        SaveLocalProfileCache(latest);
                        res->success = true;
                        res->conflictDetected = true;
                        res->profile = latest;
                        res->statusMessage = L"Sync conflict (412): reloaded latest server profile";
                    }
                    else {
                        res->success = false;
                        res->conflictDetected = true;
                        res->statusMessage = L"Sync conflict (412) and failed to reload server profile";
                    }
                }
                else {
                    res->success = false;
                    res->statusMessage = L"Profile update failed with HTTP " + std::to_wstring(statusCode);
                }
            }
            else {
                res->success = false;
                res->statusMessage = L"Network error while syncing profile.";
            }

            WinHttpCloseHandle(hRequest);
            WinHttpCloseHandle(hConnect);
            WinHttpCloseHandle(hSession);
            PostMessageW(hwndNotify, WM_PROFILE_SYNCED, 0, reinterpret_cast<LPARAM>(res));
            }).detach();
    }

} // namespace AuthAndProfileSync