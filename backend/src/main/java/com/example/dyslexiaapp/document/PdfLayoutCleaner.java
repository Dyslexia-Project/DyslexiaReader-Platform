package com.example.dyslexiaapp.document;

import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.pdmodel.PDPage;
import org.apache.pdfbox.text.PDFTextStripper;
import org.apache.pdfbox.text.TextPosition;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;

/**
 * Layout-aware cleaner for digital PDF extraction:
 * 1. Detects 2-column academic pages via vertical gutter analysis and emits
 *    full-width top banners, then left column top-to-bottom, then right column.
 * 2. Strips repeating running headers/footers and standalone page numbers across
 *    multi-page PDFs so TTS does not speak page numbers mid-sentence.
 * 3. Rejoins end-of-line soft word-wrap hyphens ("compre-\nhensible" -> "comprehensible").
 */
final class PdfLayoutCleaner {
    private static final Pattern STANDALONE_PAGE_NUMBER = Pattern.compile(
            "(?i)^(?:page\\s+|pag\\.?\\s*)?\\d{1,4}(?:\\s*(?:/|of|din)\\s*\\d{1,4})?$|^[-–—]\\s*\\d{1,4}\\s*[-–—]$");
    private static final Pattern SOFT_HYPHEN_WRAP = Pattern.compile("([\\p{L}]{2,})-\\n([\\p{Ll}]{2,})");
    private static final Pattern DIGIT_RUN = Pattern.compile("\\d+");

    private PdfLayoutCleaner() { }

    static String extractPageText(PDDocument pdf, int zeroBasedPageIndex) throws IOException {
        PDPage page = pdf.getPage(zeroBasedPageIndex);
        float pageWidth = page.getMediaBox() != null ? page.getMediaBox().getWidth() : 612f;
        float pageHeight = page.getMediaBox() != null ? page.getMediaBox().getHeight() : 792f;

        ColumnAwareStripper stripper = new ColumnAwareStripper(pageWidth, pageHeight);
        stripper.setStartPage(zeroBasedPageIndex + 1);
        stripper.setEndPage(zeroBasedPageIndex + 1);
        String defaultText = normalizeWhitespace(stripper.getText(pdf));
        if (defaultText.isBlank()) {
            return "";
        }

        String columnOrdered = stripper.tryBuildTwoColumnText();
        return columnOrdered != null ? normalizeWhitespace(columnOrdered) : defaultText;
    }

    static List<String> cleanMultiPageText(List<String> rawPages) {
        if (rawPages.isEmpty()) {
            return List.of();
        }
        int totalPages = rawPages.size();
        List<List<String>> pageLines = new ArrayList<>(totalPages);
        Map<String, Integer> headerCounts = new HashMap<>();
        Map<String, Integer> footerCounts = new HashMap<>();

        for (String page : rawPages) {
            List<String> lines = splitNonEmptyTrimmedLines(page);
            pageLines.add(lines);
            if (totalPages >= 3 && lines.size() >= 2) {
                String topKey = normalizeRepeatingKey(lines.get(0));
                if (!topKey.isEmpty() && topKey.length() <= 120) {
                    headerCounts.merge(topKey, 1, Integer::sum);
                }
                String bottomKey = normalizeRepeatingKey(lines.get(lines.size() - 1));
                if (!bottomKey.isEmpty() && bottomKey.length() <= 120) {
                    footerCounts.merge(bottomKey, 1, Integer::sum);
                }
            }
        }

        int repeatThreshold = Math.max(2, (int) Math.ceil(totalPages * 0.6));
        Set<String> repeatingHeaders = new HashSet<>();
        Set<String> repeatingFooters = new HashSet<>();
        if (totalPages >= 3) {
            headerCounts.forEach((k, count) -> {
                if (count >= repeatThreshold) repeatingHeaders.add(k);
            });
            footerCounts.forEach((k, count) -> {
                if (count >= repeatThreshold) repeatingFooters.add(k);
            });
        }

        List<String> cleaned = new ArrayList<>(totalPages);
        for (List<String> lines : pageLines) {
            if (lines.isEmpty()) {
                cleaned.add("");
                continue;
            }
            int start = 0;
            int end = lines.size();

            if (totalPages >= 2 && start < end) {
                String first = lines.get(start);
                if (isStandalonePageNumber(first)
                        || repeatingHeaders.contains(normalizeRepeatingKey(first))) {
                    start++;
                }
            }
            if (totalPages >= 2 && start < end) {
                String last = lines.get(end - 1);
                if (isStandalonePageNumber(last)
                        || repeatingFooters.contains(normalizeRepeatingKey(last))) {
                    end--;
                }
            }
            // Strip a second trailing page number if a running footer sat right above/below it
            if (totalPages >= 2 && start < end && isStandalonePageNumber(lines.get(end - 1))) {
                end--;
            }

            String joined = String.join("\n", lines.subList(start, end));
            joined = dehyphenateLineWraps(joined);
            cleaned.add(normalizeWhitespace(joined));
        }
        return cleaned;
    }

    static String dehyphenateLineWraps(String text) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        return SOFT_HYPHEN_WRAP.matcher(text).replaceAll("$1$2");
    }

    private static boolean isStandalonePageNumber(String line) {
        return STANDALONE_PAGE_NUMBER.matcher(line.strip()).matches();
    }

    private static String normalizeRepeatingKey(String line) {
        String collapsed = DIGIT_RUN.matcher(line.strip().toLowerCase(Locale.ROOT)).replaceAll("#");
        return collapsed.replaceAll("\\s+", " ").strip();
    }

    private static List<String> splitNonEmptyTrimmedLines(String page) {
        List<String> lines = new ArrayList<>();
        if (page == null || page.isBlank()) {
            return lines;
        }
        for (String line : page.split("\\n")) {
            String trimmed = line.strip();
            if (!trimmed.isEmpty()) {
                lines.add(trimmed);
            }
        }
        return lines;
    }

    private static String normalizeWhitespace(String text) {
        return text == null ? "" : text.replaceAll("[\\t\\x0B\\f\\r]+", " ")
                .replaceAll(" *\\n *", "\n").strip();
    }

    private record PositionedLine(float startX, float endX, float y, String text) { }

    private static final class ColumnAwareStripper extends PDFTextStripper {
        private final float pageWidth;
        private final float pageHeight;
        private final List<PositionedLine> lines = new ArrayList<>();

        ColumnAwareStripper(float pageWidth, float pageHeight) throws IOException {
            super();
            this.pageWidth = pageWidth > 0 ? pageWidth : 612f;
            this.pageHeight = pageHeight > 0 ? pageHeight : 792f;
            setSortByPosition(false);
        }

        @Override
        protected void writeString(String text, List<TextPosition> textPositions) throws IOException {
            super.writeString(text, textPositions);
            if (text == null || text.isBlank() || textPositions == null || textPositions.isEmpty()) {
                return;
            }
            float minX = Float.MAX_VALUE;
            float maxX = Float.MIN_VALUE;
            float avgY = 0f;
            int valid = 0;
            for (TextPosition tp : textPositions) {
                if (tp == null) continue;
                float x = tp.getXDirAdj();
                float endX = x + Math.max(0f, tp.getWidthDirAdj());
                minX = Math.min(minX, x);
                maxX = Math.max(maxX, endX);
                avgY += tp.getYDirAdj();
                valid++;
            }
            if (valid > 0) {
                lines.add(new PositionedLine(minX, maxX, avgY / valid, text.strip()));
            }
        }

        String tryBuildTwoColumnText() {
            if (lines.size() < 6) {
                return null;
            }
            // Merge fragments sharing the same visual row & column side before gutter classification
            float leftLimit = pageWidth * 0.48f;
            float rightStart = pageWidth * 0.52f;
            float topZone = pageHeight * 0.12f;
            float bottomZone = pageHeight * 0.90f;

            List<PositionedLine> merged = mergeAdjacentRowRuns(lines, pageWidth * 0.04f);
            List<PositionedLine> topBanner = new ArrayList<>();
            List<PositionedLine> leftCol = new ArrayList<>();
            List<PositionedLine> rightCol = new ArrayList<>();
            List<PositionedLine> bottomFooter = new ArrayList<>();

            int bodyTotal = 0;
            int bodySpanning = 0;

            for (PositionedLine line : merged) {
                boolean crossesGutter = line.startX() < leftLimit && line.endX() > rightStart;
                boolean isLeft = line.endX() <= rightStart;
                boolean isRight = line.startX() >= leftLimit && !isLeft;

                if (line.y() < topZone && crossesGutter) {
                    topBanner.add(line);
                    continue;
                }
                if (line.y() > bottomZone && crossesGutter) {
                    bottomFooter.add(line);
                    continue;
                }

                bodyTotal++;
                if (crossesGutter) {
                    bodySpanning++;
                } else if (isLeft) {
                    leftCol.add(line);
                } else if (isRight) {
                    rightCol.add(line);
                } else {
                    bodySpanning++;
                }
            }

            if (bodyTotal < 6) {
                return null;
            }
            double leftRatio = (double) leftCol.size() / bodyTotal;
            double rightRatio = (double) rightCol.size() / bodyTotal;
            double spanRatio = (double) bodySpanning / bodyTotal;
            if (leftCol.size() < 2 || rightCol.size() < 2
                    || leftRatio < 0.25 || rightRatio < 0.25 || spanRatio > 0.15) {
                return null;
            }

            Comparator<PositionedLine> byY = Comparator.comparingDouble(PositionedLine::y)
                    .thenComparingDouble(PositionedLine::startX);
            topBanner.sort(byY);
            leftCol.sort(byY);
            rightCol.sort(byY);
            bottomFooter.sort(byY);

            StringBuilder out = new StringBuilder();
            appendSection(out, topBanner);
            appendSection(out, leftCol);
            appendSection(out, rightCol);
            appendSection(out, bottomFooter);
            return out.toString();
        }

        private static List<PositionedLine> mergeAdjacentRowRuns(
                List<PositionedLine> raw, float maxHorizontalGap) {
            List<PositionedLine> sorted = new ArrayList<>(raw);
            sorted.sort(Comparator.comparingDouble(PositionedLine::y)
                    .thenComparingDouble(PositionedLine::startX));
            List<PositionedLine> merged = new ArrayList<>();
            for (PositionedLine run : sorted) {
                if (merged.isEmpty()) {
                    merged.add(run);
                    continue;
                }
                PositionedLine prev = merged.get(merged.size() - 1);
                boolean sameRow = Math.abs(prev.y() - run.y()) <= 3.5f;
                float gap = run.startX() - prev.endX();
                if (sameRow && gap >= -2f && gap <= maxHorizontalGap) {
                    String joiner = gap > 1.5f ? " " : "";
                    merged.set(merged.size() - 1, new PositionedLine(
                            Math.min(prev.startX(), run.startX()),
                            Math.max(prev.endX(), run.endX()),
                            (prev.y() + run.y()) / 2f,
                            (prev.text() + joiner + run.text()).strip()));
                } else {
                    merged.add(run);
                }
            }
            return merged;
        }

        private static void appendSection(StringBuilder out, List<PositionedLine> section) {
            if (section.isEmpty()) {
                return;
            }
            if (!out.isEmpty()) {
                out.append("\n\n");
            }
            for (int i = 0; i < section.size(); i++) {
                if (i > 0) out.append('\n');
                out.append(section.get(i).text());
            }
        }
    }
}
