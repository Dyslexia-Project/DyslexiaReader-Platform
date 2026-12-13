package com.example.dyslexiaapp;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.boot.test.context.SpringBootTest;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(properties = "app.security.demo-mode=true")
class DyslexiaappApplicationTests {
	@Autowired
	private JdbcTemplate jdbcTemplate;

	@Test
	void contextLoads() {
	}

	@Test
	void v3MigrationKeepsExistingPresetRows() {
		Integer presetCount = jdbcTemplate.queryForObject(
				"SELECT COUNT(*) FROM reading_profiles WHERE is_preset = TRUE", Integer.class);
		Integer incorrectlyOwnedCount = jdbcTemplate.queryForObject(
				"SELECT COUNT(*) FROM reading_profiles WHERE is_preset = TRUE AND owner_user_id IS NOT NULL",
				Integer.class);

		assertThat(presetCount).isEqualTo(3);
		assertThat(incorrectlyOwnedCount).isZero();
	}

}
